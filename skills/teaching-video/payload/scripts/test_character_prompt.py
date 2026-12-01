import unittest
from character_prompt import build_character_prompt, ORDER, OPTIONAL
from style_presets import wrap_block

class CharacterPrompt(unittest.TestCase):
    def setUp(self):
        self.fields={k:'本课已核验人物的具体视觉信息' for k in ORDER if k not in OPTIONAL}
        self.fields['BASE LAYER']='长袖麻布内搭，灰白色，覆盖躯干，位于外袍内侧。'
        self.selection={'preset_id':'L01','script_basis':'古代人物情节','matched_scope':'古典文学'}
    def test_order_ratio_and_original_style(self):
        r=build_character_prompt(self.fields,self.selection)
        self.assertEqual(r['ratio'],'3:2')
        positions=[r['prompt'].index(k) for k in ORDER if k in self.fields]
        self.assertEqual(positions,sorted(positions))
        self.assertIn(wrap_block('L01'),r['prompt'])
        self.assertIn('无肩膀、躯干、手或服装',r['prompt'])
    def test_missing_identity_rejected(self):
        del self.fields['FACE & HAIR']
        with self.assertRaises(ValueError):build_character_prompt(self.fields,self.selection)
    def test_placeholder_rejected(self):
        self.fields['SUBJECT & POSE']='[age] years old'
        with self.assertRaises(ValueError):build_character_prompt(self.fields,self.selection)
    def test_mismatched_ratio_rejected(self):
        with self.assertRaises(ValueError):build_character_prompt(self.fields,self.selection,'1.85:1')
    def test_no_garment_structure_rejected(self):
        del self.fields['BASE LAYER']
        with self.assertRaises(ValueError):build_character_prompt(self.fields,self.selection)

if __name__=='__main__':unittest.main()
