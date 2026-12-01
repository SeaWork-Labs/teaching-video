"""Contract fixtures only; these reports do not claim real teaching review."""
import copy
import unittest
import test_skill as fixtures
tools, SKILL = fixtures.tools, fixtures.SKILL

SUBJECTS = ('english','physics','chemistry','biology','science','geography')
TYPES = {'lesson_intro':'lesson_opening','lesson_explanation':'concept_instruction',
         'lesson_problem':'problem_solving','lesson_review':'review_transfer'}


class MultisubjectTests(unittest.TestCase):
    setUp = fixtures.ContractTests.setUp
    tearDown = fixtures.ContractTests.tearDown
    check = fixtures.ContractTests.check

    def general(self, subject='geography', kind='lesson_explanation'):
        data = copy.deepcopy(self.data)
        data['subject'] = subject
        data['course'].pop('author', None)
        video = data['videos'][0]
        video.update(type=kind, placement=TYPES[kind], content_scope='knowledge_scenario', text_selection='')
        for check in ('curriculum','accuracy','reasoning','representation','timing','transfer'):
            data['audit']['checks'].append({'id':f"{video['id']}_{subject}_{check}",
                'location':video['id'],'result':'pass','evidence':'Synthetic contract fixture only'})
        return data

    def test_all_new_subjects_and_stages_export_and_validate(self):
        for subject in SUBJECTS:
            for kind in TYPES:
                with self.subTest(subject=subject, kind=kind):
                    self.assertEqual(self.check(self.general(subject, kind)), [])

    def test_missing_semantic_review_rejected(self):
        data = self.general()
        data['audit']['checks'].pop()
        self.assertTrue(any('missing successful semantic review' in e for e in self.check(data)))

    def test_cannot_use_chinese_or_math_types_for_general_subject(self):
        for kind, placement in [('content','before_text_instruction'),('math_intro','lesson_opening')]:
            data = self.general();data['videos'][0].update(type=kind, placement=placement)
            self.assertTrue(any('subject/type mismatch' in e for e in self.check(data)))

    def test_scientific_and_language_claims_require_sources(self):
        for kind in ('scientific_fact','scientific_derivation','linguistic_fact'):
            data = self.general();data['claims'][0]['kind'] = kind
            self.assertEqual(self.check(data), [])
            data['claims'][0]['source_ids'] = []
            self.assertTrue(self.check(data))

    def test_input_accepts_geography_and_rejects_unknown_subject(self):
        schema=tools.load(SKILL/'assets/templates/input.schema.json')
        spec=schema['properties']['subject']
        self.assertEqual(tools.schema_errors('geography',spec,schema), [])
        self.assertTrue(tools.schema_errors('unknown',spec,schema))


if __name__ == '__main__':
    unittest.main()
