import unittest
from generation_profile import select_profile,validate_profile
from shot_grouper import group_shots
from prompt_builder import assemble_prompt
from pipeline import create_state,request_next
from selftest import shot,plan

def quota(a=100,b=100):
 return {'checked_at':'test','source':'synthetic fixture','estimate_basis':'synthetic budget',
 'models':{'seedance_2.5':{'available':a,'required':10,'unit':'credit'},'seedance_2.0_fast':{'available':b,'required':5,'unit':'credit'}}}
class ProfileTests(unittest.TestCase):
 def test_priority(self):
  self.assertEqual(select_profile(quota(10))['model'],'seedance_2.5')
  self.assertEqual(select_profile(quota(9,5))['model'],'seedance_2.0_fast')
 def test_unknown_and_insufficient(self):
  for q in (None,{},quota(0,0)):
   with self.assertRaises(ValueError):select_profile(q)
  q=quota();del q['models']['seedance_2.5']
  with self.assertRaises(ValueError):select_profile(q)
 def test_forged_limit(self):
  p=select_profile(quota());p['max_seconds']=15
  with self.assertRaises(ValueError):validate_profile(p)
 def test_end_to_end_contract_both_limits(self):
  for q,cap,model in ((quota(),30,'seedance_2.5'),(quota(0),15,'seedance_2.0_fast')):
   profile=select_profile(q);g=group_shots([shot(duration=cap)],profile=profile)[0];g['expected_voice']=[]
   g['prompt']=assemble_prompt(g,'资产','观察',['无文字'],None,'背景安静',{'mode':'silent'})
   p=plan([g]);p['generation_profile']=profile;call=request_next(create_state(p))
   self.assertEqual(call['tool'],'media_to_video');self.assertEqual(call['arguments']['model_version'],model)
   self.assertEqual(call['arguments']['duration'],cap);self.assertIn(f'{cap}秒。16:9。',call['arguments']['prompt'])
 def test_cross_profile(self):
  low=select_profile(quota(0))
  with self.assertRaises(ValueError):group_shots([shot(duration=16)],profile=low)
  with self.assertRaises(ValueError):group_shots([shot()],cap=30,profile=low)
  p=plan();p['generation_profile']=select_profile(quota())
  with self.assertRaises(ValueError):create_state(p)
 def test_missing_quota_step(self):
  p=plan();del p['generation_profile']
  with self.assertRaises(ValueError):create_state(p)
if __name__=='__main__':unittest.main()
