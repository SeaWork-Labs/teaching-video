"""旁白分流、上传与恢复；远端工具仅使用明确标记的合成字段夹具。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from selftest import plan, shot
from shot_grouper import group_shots
from prompt_builder import assemble_prompt
from pipeline import create_state, request_next, record_result
from voice_reference import bind_voice
from narration import next_narration, record_narration, fail_narration, narration_slots, checked_narration
from builtin_tools import build_video_call


def fixture():
    row=shot('s',6,text='观察水面。')
    row['voice_lines'].append('【角色开口·对白】学生——“我看到了。”')
    row['voice_windows']=[[0,2],[3,5]]
    g=group_shots([row])[0]
    g['expected_voice']=[{'id':'n1','text':'观察水面。'},{'id':'d1','text':'我看到了。'}]
    g['prompt']=assemble_prompt(g,'实验资产','观察',['无文字'],None,'背景安静',{'mode':'nobgm','ambient':'底噪','action':'轻响'})
    p=plan([g])
    return create_state(p)


def binding():
    return {'tool':'audio_to_audio_plus','schema_source':'synthetic fixture, NOT production schema',
        'text_field':'fixture_text','reference_field':'fixture_reference',
        'reference_is_list':True,'fixed_arguments':{'fixture_setting':'consistent'}}


class VoiceUpload(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.video=Path(self.temp.name)/'video.mp4';self.video.write_bytes(b'synthetic video')
        self.audio=Path(self.temp.name)/'voice.wav';self.audio.write_bytes(b'synthetic audio')
    def completed_video(self,state):
        req=request_next(state)
        self.assertEqual(req['arguments']['input_audio_urls'],[])
        self.assertNotIn('观察水面。',req['arguments']['prompt'])
        self.assertIn('我看到了。',req['arguments']['prompt'])
        with patch('pipeline.probe',return_value=6):
            record_result(state,'g1',{'request_id':req['request_id'],'path':str(self.video),'url':'https://test.invalid/video'})
    def test_split_and_upload_then_audio_call(self):
        state=fixture();del state['plan']['voice_reference']
        self.completed_video(state)
        self.assertEqual(request_next(state)['status'],'configure_narration_tool')
        state['plan']['narration_tool_binding']=binding()
        self.assertEqual(request_next(state)['status'],'upload_voice_reference')
        bind_voice(state,plan()['voice_reference'])
        req=request_next(state)
        self.assertEqual(req['status'],'submit_narration')
        self.assertEqual(req['arguments']['fixture_text'],'观察水面。')
        self.assertEqual(req['arguments']['fixture_reference'],['https://test.invalid/voice.mp3'])
        self.assertEqual(set(state['narration_jobs']),{'n1'})
        self.assertEqual(request_next(state)['status'],'awaiting_narration_result')
        with patch('narration.audio_duration',return_value=1.5):
            record_narration(state,'n1',{'request_id':req['request_id'],'path':str(self.audio)})
        self.assertEqual(request_next(state)['status'],'ready_for_composition')
    def test_video_rejects_narrator_reference(self):
        with self.assertRaises(ValueError):build_video_call('x',5,voice_ref_audio='https://test.invalid/voice')
    def test_expired_audio_reference_requires_upload(self):
        state=fixture();self.completed_video(state);state['plan']['narration_tool_binding']=binding()
        state['plan']['voice_reference']['expires_at']='2000-01-01T00:00:00Z'
        self.assertEqual(request_next(state)['status'],'upload_voice_reference')
    def test_audio_failures_bounded_and_do_not_regenerate_video(self):
        state=fixture();self.completed_video(state);state['plan']['narration_tool_binding']=binding()
        for i in range(3):
            self.assertEqual(request_next(state)['status'],'submit_narration')
            fail_narration(state,'n1','synthetic tool failure')
        self.assertEqual(request_next(state)['status'],'blocked')
        self.assertEqual(state['jobs']['g1']['attempts'],1)
    def test_dialogue_only_skips_voice_upload_and_audio_tool(self):
        state=fixture();g=state['plan']['groups'][0]
        g['shots'][0]['voice_lines']=g['shots'][0]['voice_lines'][1:]
        g['shots'][0]['voice_windows']=[[3,5]]
        g['expected_voice']=g['expected_voice'][1:]
        g['prompt']=assemble_prompt(g,'资产','观察',['无文字'],None,'安静',{'mode':'nobgm','ambient':'底噪','action':'轻响'})
        self.completed_video(state)
        self.assertEqual(request_next(state)['status'],'ready_for_composition')
    def test_wrong_audio_receipt_does_not_retry(self):
        state=fixture();self.completed_video(state);state['plan']['narration_tool_binding']=binding();request_next(state)
        with self.assertRaises(ValueError):record_narration(state,'n1',{'request_id':'wrong','path':str(self.audio)})
        self.assertEqual(request_next(state)['status'],'awaiting_narration_result')

if __name__=='__main__':unittest.main()
