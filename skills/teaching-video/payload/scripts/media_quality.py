"""文本归一化及时间锚点工具；check_voice仅供离线测试，不进入生成和交付流程。"""
import hashlib
import json
import math
import re
import unicodedata
from pathlib import Path


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def _normalized_parts(parts):
    """Normalize jointly so decimal/operator tokens retain their original word owners.

    Preserve mathematical meaning; ambiguous notation fails closed. spoken_text is
    the explicit bridge between a written formula and its actual spoken reading.
    """
    chars, owners = [], []
    superscripts = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")
    in_exponent = False
    for owner, part in enumerate(parts):
        for raw in str(part):
            if raw in "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻":
                token = ("" if in_exponent else "^") + raw.translate(superscripts)
                in_exponent = True
            else:
                in_exponent = False
                token = unicodedata.normalize('NFKC', raw).casefold().replace('−', '-')
            for c in token:
                if not c.isspace():
                    chars.append(c); owners.append(owner)
    kept, indexes = [], []
    for i, c in enumerate(chars):
        # Ordinary sentence punctuation is ignored; numeric separators are not.
        numeric_separator = (c in '.,:，' and 0 < i < len(chars)-1
                             and chars[i-1].isdigit() and chars[i+1].isdigit())
        leading_decimal = (c == '.' and i+1 < len(chars) and chars[i+1].isdigit()
                           and (i == 0 or chars[i-1] in '+-=(['))
        if c.isalnum() or c in '+-*/=<>≤≥≠≈±×÷%^°⁄∕√∞()[]{}' or numeric_separator or leading_decimal:
            kept.append(c); indexes.append(owners[i])
    return ''.join(kept), indexes


def normalize(text):
    return _normalized_parts([text])[0]


def check_voice(expected, words, duration):
    """expected=[{id,text,spoken_text?}]；words=[{word,start,end}] 实际识别词。
    严格对照按顺序连接的人声，漏词、重复、额外内容均阻断；ASR 误识别应复核重识别。
    返回逐句真实起止时间和词索引供声音锚点使用。
    """
    errors = []
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('实际时长无效')
    ids = [x['id'] for x in expected]
    if len(ids) != len(set(ids)):
        raise ValueError('人声 ID 重复')
    previous = 0.0
    for i, word in enumerate(words):
        a, b = float(word['start']), float(word['end'])
        if not all(math.isfinite(x) for x in (a, b)) or not 0 <= a < b <= duration + .05 or a < previous - .02:
            errors.append(f'word[{i}] 时间戳无效/重叠')
        previous = b
    actual, indexes = _normalized_parts([w.get('word', w.get('text', '')) for w in words])
    target = ''.join(normalize(x.get('spoken_text') or x['text']) for x in expected)
    if actual != target:
        errors.append('实际人声与脚本不一致：检查漏句、重复、错词或 ASR 误识别')
    aligned = []
    if not errors:
        cursor = 0
        for item in expected:
            text = normalize(item.get('spoken_text') or item['text'])
            if not text:
                errors.append(f"人声 {item['id']} 为空")
                continue
            selected = indexes[cursor:cursor+len(text)]
            aligned.append({'id': item['id'], 'text': item['text'],
                            'spoken_text': item.get('spoken_text') or item['text'],
                            'start': float(words[selected[0]]['start']),
                            'end': float(words[selected[-1]]['end']),
                            'words': words[selected[0]:selected[-1]+1]})
            cursor += len(text)
    return {'passed': not errors, 'errors': errors, 'expected': target, 'actual': actual,
            'aligned': aligned, 'speech_windows': [[float(w['start']), float(w['end'])] for w in words]}


def anchor_time(anchor, aligned):
    audio = next((a for a in aligned if a['id'] == anchor['audio_id']), None)
    if audio is None:
        raise ValueError('找不到对应的人声锚点')
    quote = normalize(anchor['quote'])
    text, owners = _normalized_parts([w.get('word', w.get('text', '')) for w in audio['words']])
    occurrence = int(anchor.get('occurrence', 1))
    if not quote or occurrence < 1:
        raise ValueError('锚点文本/出现次数无效')
    start = -1
    for _ in range(occurrence):
        start = text.find(quote, start + 1)
        if start < 0:
            raise ValueError('锚点引文不在实际识别人声中；数字/公式用真实读法作锚点')
    edge = anchor.get('edge', 'start')
    if edge not in ('start', 'end'):
        raise ValueError('锚点 edge 无效')
    index = owners[start if edge == 'start' else start + len(quote) - 1]
    return float(audio['words'][index][edge])
