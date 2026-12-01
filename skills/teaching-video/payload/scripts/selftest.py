"""离线回归。--media 额外用合成测试素材执行真实 ffmpeg，不调用视频模型。
测试夹具不调用真实生成或上传工具。
"""
import copy
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from generation_profile import select_profile
from voice_reference import SAMPLE, bind_voice
from style_presets import style_block, group_style
from builtin_tools import build_video_call, plan_video
from shot_grouper import group_shots
from prompt_builder import validate_group, assemble_prompt
from media_quality import check_voice, file_sha256
from timeline import observed_segments, plan_timeline, retime_overlays
from pipeline import create_state, request_next, record_result, record_failure, build_base, assemble

ROOT=Path(__file__).resolve().parents[1]
MEDIA='--media' in sys.argv
if MEDIA: sys.argv.remove('--media')


def shot(key='s1',duration=6,scene='A',text=None):
    row = {'key':key,'duration':duration,'scene_name':scene,'block':'中景，水流进入容器，液面连续升高。',
            'scene_desc':'中性背景，容器位置保持不变。',
            'voice_lines':[] if text is None else [f'【旁白·画外音，人物不开口】旁白——“{text}”']}
    row['style_selection'] = {'preset_id':'L03','script_basis':'实验容器液面变化','matched_scope':'实验仪器与可观察现象'}
    if duration > 4 and duration != float('inf'):
        row['teaching_hold_reason']='持续观察液面连续升高，不切镜以保留变化过程'
        row['motion_plan']={'camera':'固定中景','fixed_objects':'容器底座位置固定',
            'beats':[{'start':a,'end':min(a+4,duration),'visible_change':'水流持续进入，液面连续升高'} for a in range(0,int(duration),4)]}
    return row


def group(rows=None):
    return group_shots(rows or [shot()])[0]


def complete_group(rows=None):
    g=group(rows)
    g['prompt']=assemble_prompt(g,'场景资产','观察变化',['生成画面无文字'],
                               None,
                               '背景静止',{'mode':'nobgm','ambient':'室内底噪','action':'轻响'})
    g['expected_voice']=[]
    return g


def plan(groups=None):
    return {'subject':'chinese','subtitles':False,
            'voice_reference':{'url':'https://test.invalid/voice.mp3','source_sha256':file_sha256(SAMPLE),
                'upload_source':'synthetic fixture','uploaded_at':'2026-11-12T00:00:00+00:00'},
            'generation_profile':select_profile({'checked_at':'fixture','source':'synthetic test','estimate_basis':'fixture budget',
                'models':{'seedance_2.5':{'available':0,'required':1,'unit':'credit'},
                          'seedance_2.0_fast':{'available':1,'required':1,'unit':'credit'}}}),
            'duration_spec':{'min_seconds':5,'max_seconds':60},'overlays':[],
            'groups':groups or [complete_group()]}


def errors(g,style=None,**kw):
    return [x for x in validate_group(g,group_style(g)[1] if style is None else style,**kw) if x['level']=='error']


class Regression(unittest.TestCase):
    def test_only_model(self):
        p=plan_video('test',15).as_dict()
        self.assertEqual(list(p),['primary'])
        self.assertEqual(p['primary']['arguments']['duration'],15)
        with self.assertRaises(ValueError): build_video_call('x',15,model='unavailable-model')
        for duration in (2,16,5.5,True,float('nan')):
            with self.assertRaises((ValueError,OverflowError)): build_video_call('x',duration,model='seedance_2.0_fast')

    def test_audio_and_continuation_contract(self):
        c=build_video_call('x',15,image_urls=['image'],video_urls=['video'])
        self.assertEqual(c.tool_name,'media_to_video')
        self.assertEqual(c.tool_args['input_audio_urls'],[])
        self.assertEqual(c.tool_args['input_video_urls'],['video'])

    def test_no_truncation_short_tail_or_zero_shot(self):
        for ds in ([16],[15,2],[.4,.4,.4],[0],[-2],[float('inf')]):
            with self.assertRaises(ValueError):
                group_shots([shot(str(i),d) for i,d in enumerate(ds)])

    def test_rebalance_tail(self):
        gs=group_shots([shot(str(i),d) for i,d in enumerate([10,10,10,2])])
        self.assertEqual([g['integer_seconds'] for g in gs],[10,10,12])
        self.assertEqual([s['key'] for g in gs for s in g['shots']],['0','1','2','3'])

    def test_scene_and_rounding(self):
        gs=group_shots([shot('a',5.2,'A'),shot('b',5.2,'B')])
        self.assertEqual(len(gs),2)
        g=group([shot('a',1.1),shot('b',1.1),shot('c',3.1)])
        self.assertTrue(all(b>a for a,b in zip(g['boundaries'],g['boundaries'][1:])))
        self.assertEqual(g['boundaries'][-1],5)

    def test_prompt_multi_sentence_detected(self):
        g=group([shot(text='第一句。第二句。')])
        self.assertTrue(any('一个完整语义句' in x['message'] for x in errors(g)))
        g['shots'][0]['voice_lines']=['【旁白】一句。']
        self.assertTrue(any('画外音' in x['message'] for x in errors(g)))

    def test_optional_film_but_no_mixed_film(self):
        self.assertFalse(errors(group()))
        self.assertTrue(errors(group(),'参考《甲》与《乙》'))
        self.assertTrue(errors(group(),'参考《甲》，二维动画'))
        self.assertFalse(errors(group(),style_block('L03')))

    def test_teaching_hold(self):
        s=shot(duration=15,text='先观察。')
        s['voice_lines'].append('【旁白·画外音，人物不开口】旁白——“再比较。”')
        s['teaching_hold_reason']='观察液面连续上升，切镜会遮断过程'
        s['voice_windows']=[[1,5],[8,12]]
        self.assertFalse(errors(group([s])))
        s['voice_windows']=[[1,8],[7,12]]
        self.assertTrue(errors(group([s])))

    def test_real_voice_detects_missing_duplicate_and_wrong_numbers(self):
        expected=[{'id':'a','text':'三加二等于五'}]
        good=[{'word':'三加二等于五','start':.2,'end':2}]
        self.assertTrue(check_voice(expected,good,5)['passed'])
        for text in ['三加二','三加二等于五三加二等于五','三加二等于六']:
            self.assertFalse(check_voice(expected,[{'word':text,'start':.2,'end':2}],5)['passed'])
        self.assertTrue(check_voice([{'id':'a','text':'3+2=5','spoken_text':'三加二等于五'}],good,5)['passed'])

    def test_spoken_english(self):
        q=check_voice([{'id':'a','text':'It is sunny.'}],
                      [{'word':'It','start':.1,'end':.3},{'word':'is','start':.4,'end':.6},{'word':'sunny','start':.7,'end':1.2}],5)
        self.assertTrue(q['passed'])
        self.assertEqual(q['aligned'][0]['end'],1.2)

    def test_planned_mapping_requires_no_review(self):
        g=group()
        u={'group_id':'g1','path':'x','duration':6.4}
        segment=observed_segments([g],[u])[0]
        self.assertEqual(segment['end'],6.4)
        self.assertEqual(segment['timing_origin'],'script_estimate')
        self.assertNotIn('speech_windows',segment)

    def test_actual_rounding_dissolve_and_overlay_mapping(self):
        gs=[group([shot('a',10,'A')]),group([shot('b',10,'B')]),group([shot('c',10,'C')])]
        for i,g in enumerate(gs): g['group_id']=str(i)
        units=[{'group_id':str(i),'path':str(i),'duration':10,'shot_boundaries':[0,10],
                'visual_verified':True,'speech_windows':[]} for i in range(3)]
        timeline=plan_timeline(observed_segments(gs,units))
        self.assertAlmostEqual(timeline['total_duration'],28.4)
        overlays=[{'shot_id':'c','text':'标签','global_start':20,'global_end':23}]
        result=retime_overlays(overlays,timeline)
        self.assertAlmostEqual(result[0]['start'],18.4)
        self.assertAlmostEqual(result[0]['end'],21.4)

    def test_voice_anchor_uses_actual_words(self):
        g=group([shot('a',6)])
        q=check_voice([{'id':'v','text':'看水面'}],[{'word':'看','start':1,'end':1.2},{'word':'水面','start':2,'end':2.5}],6)
        unit={'group_id':'g1','path':'x','duration':6,'shot_boundaries':[0,6],
              'visual_verified':True,**{k:q[k] for k in ['speech_windows','aligned']}}
        tl=plan_timeline(observed_segments([g],[unit]))
        o={'shot_id':'a','global_start':0,'global_end':2,'anchor':{'audio_id':'v','quote':'水面','edge':'start','occurrence':1}}
        result=retime_overlays([o],tl)
        self.assertEqual((result[0]['start'],result[0]['end']),(2,4))

    def test_no_crossfade_over_speech(self):
        segments=[{'start':0,'end':10,'scene':'A','speech_windows':[[9.3,10]]},
                  {'start':0,'end':10,'scene':'B','speech_windows':[[0,.6]]}]
        tl=plan_timeline(segments)
        self.assertEqual(tl['transitions'],[0])
        self.assertEqual(tl['total_duration'],20)
        del segments[0]['speech_windows']
        self.assertEqual(plan_timeline(segments)['transitions'],[0])

    def test_retry_limit_and_recovery(self):
        state=create_state(plan())
        for i in range(3):
            req=request_next(state)
            self.assertEqual(req['status'],'submit')
            self.assertEqual(request_next(state)['status'],'awaiting_result')
            state=json.loads(json.dumps(state))
            record_failure(state,'g1','synthetic failure')
        self.assertEqual(request_next(state)['status'],'blocked')
        self.assertEqual(state['jobs']['g1']['attempts'],3)

    def test_same_scene_dependency(self):
        a=complete_group([shot('a')]);b=complete_group([shot('b')]);b['group_id']='g2'
        state=create_state(plan([a,b]));request_next(state)
        self.assertEqual(state['plan']['groups'][1]['depends_on'],'g1')
        self.assertEqual(request_next(state)['status'],'awaiting_result')

    def test_adapter_preserves_source_voice(self):
        from delivery_adapter import prepare_group_fields
        row=shot(text='先看。')
        row['audio']=[{'id':'a1','text':'先看。','start':1,'end':2}]
        original=copy.deepcopy(row)
        # The execution group gets a copy, leaving the source delivery untouched.
        g=group([copy.deepcopy(row)])
        prepare_group_fields(g)
        self.assertEqual(row,original)
        self.assertEqual(g['expected_voice'],[{'id':'a1','text':'先看。'}])
        self.assertEqual(g['shots'][0]['voice_windows'],[[1.,2.]])
        prompt=assemble_prompt(g,'场景','观察',['无文字'],None,'静止',
                               {'mode':'nobgm','ambient':'底噪','action':'轻响'})
        self.assertIn('后期旁白预留（1至2秒）',prompt)
        self.assertNotIn('先看。',prompt)

    def test_explicit_style_override(self):
        g=group()
        self.assertTrue(errors(g,'真人实拍',subject='physics'))
        self.assertTrue(errors(g,'真人实拍',subject='physics',allow_live_action=True))
        self.assertFalse(errors(g,style_block('L03'),subject='physics'))

    @unittest.skipUnless(MEDIA,'用 --media 执行真实 ffmpeg 与渲染测试')
    def test_real_media_pipeline(self):
        from compose import concat_scene_segments
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            paths=[]
            for i,color in enumerate(['blue','green']):
                path=root/f'u{i}.mp4';paths.append(path)
                subprocess.run(['ffmpeg','-y','-v','error','-f','lavfi','-i',f'color=c={color}:s=320x180:r=24:d=5',
                                '-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','5','-c:v','libx264',
                                '-c:a','aac','-pix_fmt','yuv420p',str(path)],check=True)
            a=complete_group([shot('a',5,'A')]);b=complete_group([shot('b',5,'B')]);b['group_id']='g2'
            p=plan([a,b]);p['overlays']=[{'id':'o','shot_id':'b','purpose':'key_word','text':'water','global_start':6,'global_end':8}]
            state=create_state(p)
            for i,path in enumerate(paths):
                req=request_next(state)
                report={'request_id':req['request_id'],'path':str(path),'url':f'https://test.invalid/{i}'}
                self.assertEqual(record_result(state,f'g{i+1}',report)['status'],'generated')
            base=build_base(state,str(root/'base.mp4'))
            self.assertAlmostEqual(base['timeline']['total_duration'],10,places=2)
            result=assemble(state,str(root/'final.mp4'))
            self.assertEqual(state['status'],'complete')
            self.assertTrue(Path(result['final_mp4']).is_file())
            # Real mixed hard-cut/xfade chain, repeated input path, no audio overlap.
            segs=[{'path':str(paths[0]),'start':0,'end':2,'scene':'A','speech_windows':[]},
                  {'path':str(paths[0]),'start':2,'end':5,'scene':'B','speech_windows':[[0,.5],[2.5,3]]},
                  {'path':str(paths[1]),'start':0,'end':5,'scene':'C','speech_windows':[[0,.5]]}]
            concat_scene_segments(segs,str(root/'mixed.mp4'),w=320,h=180)
            self.assertTrue((root/'mixed.mp4').is_file())


if __name__=='__main__':
    unittest.main(verbosity=2)
