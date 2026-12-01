import copy
import tempfile
import unittest
from pathlib import Path
from course_animation import validate_design,context,load_demos,file_sha256

class CourseAnimation(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.media=Path(self.tmp.name)/'base.mp4';self.media.write_bytes(b'fixture')
        self.script=Path(self.tmp.name)/'custom.py';self.script.write_text('# per-course fixture')
        def anchor(q,edge='start'):return {'audio_id':'a','quote':q,'edge':edge}
        self.plan={'subject':'physics','groups':[{'shots':[{'key':'s'}]}],
          'animation_design':{'decisions':[{'shot_id':'s','route':'code','reason':'precise relation'}],
          'animations':[{'id':'custom','shot_id':'s','objective':'o','objects':['o'],'process':['p'],
          'conclusion':'c','invariants':['i'],'assumptions':['a'],'evidence':['source'],
          'start_anchor':anchor('开始'),'end_anchor':anchor('结束','end'),
          'events':[{'id':'e','description':'motion','anchor':anchor('运动')}]}]}}
        self.tl={'segments':[{'key':'s','path':str(self.media),'start':0,'end':10,'output_start':5,
          'aligned':[{'id':'a','words':[{'word':'开始','start':1,'end':2},
          {'word':'运动','start':4,'end':5},{'word':'结束','start':7,'end':9}]}]}]}
        self.plan['animation_design']['animations'][0]['style_selection'] = {
            'preset_id':'A01','script_basis':'本课运动事件','matched_scope':'物理真实性降级',
            'fallback':{'reason':'physical_accuracy','live_action_preset_id':'L03',
                        'physical_requirement':'运动方向必须与事件相符',
                        'failure_risk':'关键事件方向错误会误导观察',
                        'assessment_basis':'Synthetic fixture only'}}
    def test_dynamic_topic_and_alignment(self):
        ctx=context(self.plan,self.tl);slot=ctx['slots'][0]
        self.assertEqual((slot['start'],slot['end'],slot['duration']),(6,14,8))
        self.assertEqual(slot['events'][0]['time'],3)
    def test_skip(self):
        self.plan['animation_design']={'decisions':[{'shot_id':'s','route':'seedance','reason':'context only'}],'animations':[]}
        self.assertEqual(context(self.plan,self.tl)['slots'],[])
    def test_require_decision(self):
        del self.plan['animation_design']
        with self.assertRaises(ValueError):validate_design(self.plan)
    def test_conflicting_window(self):
        self.plan['animation_design']['animations'][0]['start_anchor']['offset']=8
        with self.assertRaises(ValueError):context(self.plan,self.tl)
    def test_hash_changes_when_base_changes(self):
        old=context(self.plan,self.tl)['context_sha256'];self.media.write_bytes(b'changed')
        self.assertNotEqual(context(self.plan,self.tl)['context_sha256'],old)
    def report(self):
        return {'id':'custom','path':str(self.media),'script_path':str(self.script),
          'media_sha256':file_sha256(self.media),'script_sha256':file_sha256(self.script),
          'context_sha256':context(self.plan,self.tl)['context_sha256']}
    def test_accept_and_reject_stale_code(self):
        self.plan['teaching_demos']=[self.report()]
        self.assertEqual(len(load_demos(self.plan,self.tl,lambda p:8)[1]),1)
        self.script.write_text('# changed')
        with self.assertRaises(ValueError):load_demos(self.plan,self.tl,lambda p:8)
    def test_missing_review_or_wrong_duration(self):
        self.plan['teaching_demos']=[self.report()]
        with self.assertRaises(ValueError):load_demos(self.plan,self.tl,lambda p:7)
        self.assertEqual(len(load_demos(self.plan,self.tl,lambda p:8)[1]),1)

if __name__=='__main__':unittest.main(verbosity=2)
