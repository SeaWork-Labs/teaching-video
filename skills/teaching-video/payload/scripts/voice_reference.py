"""包内音色样本的上传回执与必填 URL。宿主执行真实上传。"""
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlparse
from media_quality import file_sha256

SAMPLE = Path(__file__).resolve().parents[1] / 'assets/voice-reference/旁白音色参考.mp3'

def valid_url(value):
    if not isinstance(value, str):
        raise ValueError('音色参考必须是上传返回的 HTTP(S) URL')
    parsed = urlparse(value)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        raise ValueError('音色参考必须是上传返回的 HTTP(S) URL，不接受本地路径')
    return value

def upload_request():
    return {'status':'upload_voice_reference', 'path':str(SAMPLE),
            'source_sha256':file_sha256(SAMPLE),
            'instruction':'宿主立即上传此音频，取得audio_to_audio_plus可读取的URL，并用bind-voice登记真实上传回执；完成后继续next。'}

def validate_receipt(receipt):
    if not isinstance(receipt, dict):
        raise ValueError('缺少音色上传回执')
    valid_url(receipt.get('url'))
    if receipt.get('source_sha256') != file_sha256(SAMPLE):
        raise ValueError('上传音色必须对应包内样本')
    if not receipt.get('upload_source') or not receipt.get('uploaded_at'):
        raise ValueError('须记录真实上传工具/回执来源和上传时间')
    stamp = datetime.fromisoformat(receipt['uploaded_at'].replace('Z','+00:00'))
    if stamp.tzinfo is None:
        raise ValueError('上传时间须含时区')
    if receipt.get('expires_at'):
        end = datetime.fromisoformat(receipt['expires_at'].replace('Z','+00:00'))
        if end.tzinfo is None or end <= datetime.now(timezone.utc):
            raise ValueError('音色URL已过期，重新上传包内样本')
    return receipt['url']

def bind_voice(state, receipt):
    url = validate_receipt(receipt)
    state['plan']['voice_reference'] = receipt
    state['plan']['voice_ref_url'] = url
    return {'status':'voice_reference_ready','url':url}
