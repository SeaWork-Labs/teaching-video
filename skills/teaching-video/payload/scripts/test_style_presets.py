"""Style contracts only; no generated media or visual review claimed."""
import unittest
from unittest.mock import patch
from style_presets import catalog, style_block, wrap_block, group_style, validate_selection, asset_prompt
from prompt_builder import assemble_prompt, validate_group
from shot_grouper import group_shots
from pipeline import create_state, request_next
from builtin_tools import build_image_call
from course_animation import validate_design
from selftest import shot, plan


def selection(key='L03'):
    result={'preset_id':key,'script_basis':'测试脚本指定的实验环境与液面变化','matched_scope':'科研实验中的可观察现象'}
    if key == 'A01':
        result['fallback']={'reason':'physical_accuracy','live_action_preset_id':'L03',
            'physical_requirement':'封闭管道内液量守恒与流向正确',
            'failure_risk':'复杂遮挡和接触可能使液体穿透管壁并误导教学',
            'assessment_basis':'Synthetic contract fixture; not an actual model failure'}
    return result


def group(key='L03', group_id='g1', shot_id='s1'):
    row=shot(key=shot_id);row['style_selection']=selection(key)
    g=group_shots([row])[0];g['group_id']=group_id;g['expected_voice']=[]
    g['prompt']=assemble_prompt(g,'实验资产','观察变化',['生成画面无文字'],None,'无抢眼背景运动',
                               {'mode':'nobgm','ambient':'室内底噪','action':'水声'})
    return g


class StylePresets(unittest.TestCase):
    def test_all_ten_blocks_verbatim_in_prompt_and_asset(self):
        entries=catalog()['presets']
        self.assertEqual(sum(e['mode']=='live_action' for e in entries),9)
        self.assertEqual(sum(e['mode']=='animation' for e in entries),1)
        for entry in entries:
            with self.subTest(preset=entry['id']):
                g=group(entry['id']);self.assertIn(wrap_block(entry['id']),g['prompt'])
                self.assertFalse([x for x in validate_group(g,style_block(entry['id']),assembled_text=g['prompt']) if x['level']=='error'])
                prompt=asset_prompt('无字容器，完整结构，中性背景。', selection(entry['id']))
                self.assertEqual(build_image_call(prompt).tool_args['prompt'],prompt)

    def test_arbitrary_or_mutated_style_rejected(self):
        g=group()
        for style in ('二维动画','参考《其他电影》',style_block('L03')+'自行补写风格'):
            with self.assertRaises(ValueError):
                assemble_prompt(g,'资产','观察',['无字'],style,'安静',{'mode':'silent'})
        changed=g['prompt'].replace('奥本海默','新片名')
        self.assertTrue([x for x in validate_group(g,style_block('L03'),assembled_text=changed) if x['level']=='error'])
        with self.assertRaises(ValueError):build_image_call('真人电影风格的实验室')

    def test_physics_is_live_action_without_user_confirmation(self):
        p=plan([group()]);p['subject']='physics'
        p['animation_design']={'decisions':[{'shot_id':'s1','route':'seedance','reason':'普通可观察液面变化'}],'animations':[]}
        state=create_state(p)
        self.assertEqual(request_next(state)['status'],'submit')
        self.assertNotIn('user_style_request',state['plan'])

    def test_animation_requires_physical_fallback(self):
        for mutate in (lambda s:s.pop('fallback'),lambda s:s['fallback'].update(reason='children'),
                       lambda s:s['fallback'].update(physical_requirement=''),
                       lambda s:s['fallback'].update(live_action_preset_id='A01')):
            s=selection('A01');mutate(s)
            with self.assertRaises(ValueError):validate_selection(s)
        self.assertEqual(validate_selection(selection('A01'))['mode'],'animation')

    def test_generation_groups_split_by_style(self):
        rows=[shot('a'),shot('b'),shot('c')]
        for row,key in zip(rows,('L03','A01','L03')):row['style_selection']=selection(key)
        self.assertEqual(len(group_shots(rows)),3)
        mixed=group();mixed['shots'].append(rows[1])
        with self.assertRaises(ValueError):group_style(mixed)
        self.assertEqual(len(group_shots(rows,respect_scenes=False)),3)

    def test_no_cross_style_continuation_and_return_to_live(self):
        gs=[group('L03','g1','s1'),group('A01','g2','s2'),group('L03','g3','s3')]
        state=create_state(plan(gs))
        self.assertEqual([g['depends_on'] for g in state['plan']['groups']],[None,None,None])
        same=[group('L03','g1','s1'),group('L03','g2','s2')]
        self.assertEqual(create_state(plan(same))['plan']['groups'][1]['depends_on'],'g1')

    def test_cannot_append_second_preset(self):
        g=group();g['prompt']+='\n'+wrap_block('A01')
        with self.assertRaises(ValueError):create_state(plan([g]))

    def test_supplied_natural_eye_highlights_preserved(self):
        g=group('A01')
        self.assertIn('眼睛具有通透的角膜反射与自然高光',g['prompt'])
        g['shots'][0]['block']+='眼睛发光。'
        self.assertTrue(any('眼部光效' in x['message'] for x in validate_group(g,style_block('A01'))))

    def test_code_animation_cannot_bypass_physical_gate(self):
        p={'subject':'physics','groups':[{'shots':[{'key':'s'}]}],
           'animation_design':{'decisions':[{'shot_id':'s','route':'code','reason':'test'}],
              'animations':[{'id':'a','shot_id':'s'}]}}
        with self.assertRaisesRegex(ValueError,'style_selection'):validate_design(p)

if __name__ == '__main__':unittest.main()
