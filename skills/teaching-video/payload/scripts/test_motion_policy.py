"""镜头节奏回归：只验证本地规则，不代表生成视频已经通过验收。"""
import copy
import unittest
from style_presets import style_block
from prompt_builder import validate_group, assemble_prompt
from timeline import observed_segments


def fixture():
    return {'group_id':'g1','integer_seconds':12,'boundaries':[0,12],
            'shots':[{'key':'s1','duration':12,'scene_name':'A',
            'block':'0-4s：水流注入。4-8s：切近景，液面升高。8-12s：切侧面，波纹衰减。',
            'scene_desc':'容器底座位置固定。','voice_lines':[],
            'style_selection':{'preset_id':'L03','script_basis':'观察实验容器水流','matched_scope':'实验观察'}}]}


def failures(g):
    return [x for x in validate_group(g,style_block('L03')) if x['level']=='error']


def hold():
    g=fixture();s=g['shots'][0]
    s.update(block='固定中景，液面连续上升。',
        teaching_hold_reason='连续观察液面上升全过程，避免剪切遮断观察',
        motion_plan={'camera':'摄像机固定中景','fixed_objects':'容器底座位置固定',
        'beats':[{'start':a,'end':a+4,'visible_change':'水流进入，液面持续上升'} for a in (0,4,8)]})
    return g


class MotionPolicy(unittest.TestCase):
    def test_normal_cuts(self):
        self.assertFalse(failures(fixture()))
        g=fixture();g['integer_seconds']=7;g['boundaries']=[0,7]
        g['shots'][0]['block']='0-3s：水流注入。3-7s：切近景，液面升高。'
        self.assertFalse(failures(g))

    def test_reject_long_or_short_normal(self):
        for block in ('固定中景观察容器。','0-2s：注水。2-6s：液面上升。6-9s：切侧面。9-12s：波纹衰减。'):
            g=fixture();g['shots'][0]['block']=block
            self.assertTrue(failures(g))

    def test_reason_alone_not_enough(self):
        g=hold();del g['shots'][0]['motion_plan']
        self.assertTrue(failures(g))
        g=hold();g['shots'][0]['teaching_hold_reason']='便于观察'
        self.assertTrue(failures(g))

    def test_hold_coverage(self):
        self.assertFalse(failures(hold()))
        for value in ([],[{'start':0,'end':12,'visible_change':'液面上升'}],
                      [{'start':0,'end':4,'visible_change':'保持不变'}]):
            g=hold();g['shots'][0]['motion_plan']['beats']=value
            self.assertTrue(failures(g))
        g=hold();g['shots'][0]['motion_plan']['beats'][1]['start']=5
        self.assertTrue(failures(g))

    def test_specific_fixed_object_and_freeze(self):
        self.assertFalse(failures(hold()))
        for text in ('保持不变。','整个画面静止。','冻结时间。'):
            g=hold();g['shots'][0]['block']=text
            self.assertTrue(failures(g))

    def test_beats_reach_prompt(self):
        g=hold()
        p=assemble_prompt(g,'@场景1','观察注水',['画面无文字'],None,'背景不抢焦点',
                          {'mode':'nobgm','ambient':'室内底噪','action':'注水声'})
        self.assertIn('动作进程（8至12秒）：水流进入，液面持续上升',p)
        self.assertIn('摄像机固定中景',p)
        self.assertIn('位置固定的对象：容器底座位置固定',p)

    def test_actual_internal_cuts_map_back_to_source_shot(self):
        g=fixture()
        u={'group_id':'g1','path':'fixture','duration':12,'shot_boundaries':[0,3.8,8.2,12],
           'visual_verified':True,'speech_windows':[]}
        segments=observed_segments([g],[u])
        self.assertEqual(len(segments),1)
        self.assertEqual((segments[0]['key'],segments[0]['end']),('s1',12))
        u['shot_boundaries']=[0,12]
        self.assertEqual(observed_segments([g],[u])[0]['end'],12)

if __name__=='__main__':unittest.main(verbosity=2)
