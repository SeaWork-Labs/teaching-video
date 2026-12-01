#!/usr/bin/env python3
"""本地音频接缝：诊断、保时长微淡化、显式缩时交叉淡化、原画面回封装。"""
import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

RATE = 48000
# AAC 帧长 1024 samples；44.1kHz 解码后单帧 priming/padding 约 23.2ms，留 2ms 余量。
# 仅用于容忍零起点、等内容素材解码尾部的一帧填充静音；差值大于此值仍拒绝自动处理。
ENDPOINT_TOLERANCE_SEC = 1024 / 44100 + 0.002
EXTENSIONS = {'.mp4', '.mov', '.mkv', '.webm', '.avi', '.wav', '.flac', '.mp3', '.m4a', '.aac', '.ogg'}

class Stop(RuntimeError):
    """安全中止：错误信息可直接展示给使用者。"""

def command(argv):
    p = subprocess.run([str(a) for a in argv], capture_output=True, text=True, errors='replace', timeout=3600)
    if p.returncode:
        raise Stop(f"命令失败({p.returncode})：{json.dumps([str(a) for a in argv], ensure_ascii=False)}\n{p.stderr[-2500:]}")
    return p

def ff(*args):
    return command(['ffmpeg', '-nostdin', '-hide_banner', '-nostats', '-n', *args])

def inp(path):
    return ['-protocol_whitelist', 'file,pipe', '-i', str(path)]

def local(value):
    p = Path(value).expanduser().resolve(strict=True)
    if not p.is_file() or p.suffix.lower() not in EXTENSIONS:
        raise Stop('仅接受存在的本地媒体文件；不接受 URL、播放列表或未知文件格式。')
    return p

def available():
    for name in ('ffmpeg', 'ffprobe'):
        if not shutil.which(name):
            raise Stop(f'缺少 {name}；请准备本地 FFmpeg，脚本不自动安装或联网。')
    return command(['ffmpeg', '-version']).stdout.splitlines()[0]

def finite(value):
    try:
        x = float(value)
        return x if math.isfinite(x) else None
    except (ValueError, TypeError):
        return None

def info(path):
    d = json.loads(command(['ffprobe', '-v', 'error', '-protocol_whitelist', 'file,pipe', '-show_streams', '-show_format', '-of', 'json', str(path)]).stdout)
    a = [s for s in d.get('streams', []) if s.get('codec_type') == 'audio']
    v = [s for s in d.get('streams', []) if s.get('codec_type') == 'video' and not s.get('disposition', {}).get('attached_pic')]
    if len(a) != 1:
        raise Stop(f'{path.name} 需要恰好一条音轨，实际 {len(a)} 条；先明确轨道选择。')
    return {'path': str(path), 'audio': a[0], 'video': v, 'format': d.get('format', {}), 'stream_count': len(d.get('streams', []))}

def duration(meta):
    x = finite(meta['audio'].get('duration'))
    if x is None and not meta['video']:
        x = finite(meta['format'].get('duration'))
    if x is None or x <= 0:
        raise Stop('无法确定音频时长；先导出 PCM 音轨并核对时间轴。')
    return x

def measure(path, target=-16, peak=-1):
    p = ff(*inp(path), '-map', '0:a:0', '-af', f'loudnorm=I={target}:TP={peak}:LRA=11:print_format=json', '-f', 'null', '-')
    blocks = re.findall(r'\{[^{}]*\}', p.stderr, re.S)
    if not blocks:
        raise Stop('没有获得 loudnorm 测量结果。')
    return json.loads(blocks[-1])

def output_paths(value, inputs, suffix):
    out = Path(value).expanduser().resolve()
    report = out.with_suffix(out.suffix + '.report.json')
    if out.suffix.lower() != suffix:
        raise Stop(f'本命令只输出 {suffix}。')
    if out in inputs or report in inputs or out.exists() or report.exists():
        raise Stop('输出或报告已存在，或与输入重名；请选择新路径，不覆盖原件。')
    return out, report

def dump(data, path=None):
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('x', encoding='utf-8') as f:
            f.write(text)
    else:
        print(text, end='')

def publish(tmp, out, report, payload):
    # 输出路径再次检查并以排他创建复制；不覆盖执行期间新出现的文件。
    if out.exists() or report.exists():
        raise Stop('输出路径已被占用；保留已有文件。')
    with out.open('xb') as dest, tmp.open('rb') as src:
        shutil.copyfileobj(src, dest)
    dump(payload, report)
    dump({'output': str(out), 'report': str(report), 'status': payload['status'], 'warnings': payload.get('warnings', [])})

def analyze(args):
    version = available()
    paths = [local(args.a), local(args.b)]
    specs = [info(p) for p in paths]
    values = [measure(p) for p in paths]
    risks = ['数值无法判断字词截断、呼吸或音色；必须听检接缝。', '默认不改动任何媒体。']
    if specs[0]['audio'].get('sample_rate') != specs[1]['audio'].get('sample_rate'):
        risks.append('采样率不同，若处理可显式统一到 48 kHz；这不证明它就是异响原因。')
    if specs[0]['audio'].get('channels') != specs[1]['audio'].get('channels'):
        risks.append('声道不同，必须选择输出布局后才能自动处理。')
    levels = [finite(v.get('input_i')) for v in values]
    delta = abs(levels[0] - levels[1]) if all(x is not None for x in levels) else None
    if delta is not None and delta > 2:
        risks.append('整段积分响度差超过 2 LU（筛查提示，非接缝诊断或统一验收线）。')
    if any(s['audio'].get('codec_name') in ('aac', 'mp3') for s in specs):
        risks.append('有损源可能存在 priming/padding；先检查解码后的实际起止，不预设已有缝隙。')
    result = {'status': 'measured_not_listened', 'ffmpeg': version, 'inputs': specs, 'measurements': values,
              'integrated_difference_lu': delta, 'warnings': risks}
    if args.json:
        rp = Path(args.json).expanduser().resolve()
        if rp in paths:
            raise Stop('报告不能覆盖输入。')
        if rp.exists():
            raise Stop('报告文件已存在；请换一个 --json 路径，不覆盖已有报告。')
        dump(result, rp)
    dump(result)

def clip_timeline(meta, decoded_seconds):
    # 纯音频以 PCM 样本时长为准。视频仅自动处理简单、零起点且端点差<=20ms的素材。
    if not meta['video']:
        return decoded_seconds, None
    if len(meta['video']) != 1:
        raise Stop('多视频轨需要人工指定画面轨。')
    video = meta['video'][0]
    vd = finite(video.get('duration'))
    ast = finite(meta['audio'].get('start_time'))
    vst = finite(video.get('start_time'))
    if vd is None or ast is None or vst is None or abs(ast) > .002 or abs(vst) > .002:
        raise Stop('视频/音轨时长或起点不明确、非零；先确认同步关系，不自动消除偏移。')
    delta = decoded_seconds - vd
    if abs(delta) > ENDPOINT_TOLERANCE_SEC:
        raise Stop(f'音轨与视频时长差 {delta:.6f}s 超出单帧容差{ENDPOINT_TOLERANCE_SEC*1000:.1f}ms；先诊断缺帧/起点偏移/尾部内容，不自动截断或补齐。')
    return vd, {'decoded_minus_video_seconds': delta, 'policy': f'仅把<=单帧({ENDPOINT_TOLERANCE_SEC*1000:.1f}ms)尾部差调整到视频长度，需听检尾字；不是已证明的编码延迟修复'}

def normalized(src, dest, args):
    m = measure(src, args.target_lufs, args.true_peak)
    keys = ('input_i', 'input_tp', 'input_lra', 'input_thresh', 'target_offset')
    if any(finite(m.get(k)) is None for k in keys):
        raise Stop('响度测量无效/全静音/过短，不能可靠两遍归一；去掉 --normalize 并人工复核。')
    if args.target_lufs - float(m['input_i']) > 12:
        raise Stop('请求增益超过12dB安全边界，可能抬高底噪；先人工决定，不自动放大。')
    chain = (f'loudnorm=I={args.target_lufs}:TP={args.true_peak}:LRA=11:'
             f"measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
             f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true:print_format=json")
    p = ff(*inp(src), '-af', chain, '-ar', str(RATE), '-c:a', 'pcm_f32le', str(dest))
    second = json.loads(re.findall(r'\{[^{}]*\}', p.stderr, re.S)[-1])
    if second.get('normalization_type') == 'dynamic' and not args.allow_dynamic:
        raise Stop('loudnorm 回退到动态模式；未允许压缩动态，已停止。若接受该变化再加 --allow-dynamic。')
    return {'first_pass': m, 'second_pass': second, 'remeasured': measure(dest, args.target_lufs, args.true_peak)}

def fix(args):
    version = available()
    paths = [local(args.a), local(args.b)]
    specs = [info(p) for p in paths]
    out, report = output_paths(args.output, paths, '.wav')
    if args.mode == 'overlap' and not args.allow_shortening:
        raise Stop('overlap 会缩短总时长；必须显式 --allow-shortening，不可直接替换硬切视频音轨。')
    channels = [s['audio'].get('channels') for s in specs]
    ch = args.channels or (channels[0] if channels[0] == channels[1] else None)
    if ch not in (1, 2) or any(c not in (1, 2) for c in channels):
        raise Stop('只支持单/双声道；不一致时显式 --channels 1 或 2，多声道需专业混音。')
    plan = {'status': 'plan_only', 'mode': args.mode, 'output': str(out), 'report': str(report),
            'sample_rate': RATE, 'channels': ch, 'normalize': args.normalize,
            'fade_ms': args.fade_ms, 'overlap_seconds': args.overlap_sec,
            'warning': '数值测量不替代听检；默认只输出计划，加 --apply 才处理媒体。'}
    if not args.apply:
        dump(plan)
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='join_', dir=out.parent) as td:
        work = Path(td)
        clips, lengths, adjustments, norm_reports = [], [], [], []
        for i, p in enumerate(paths):
            raw = work / f'raw{i}.wav'
            ff(*inp(p), '-map', '0:a:0', '-vn', '-ar', str(RATE), '-ac', str(ch), '-c:a', 'pcm_f32le', str(raw))
            decoded = duration(info(raw))
            length, adjustment = clip_timeline(specs[i], decoded)
            samples = round(length * RATE)
            stage = work / f'length{i}.wav'
            ff(*inp(raw), '-af', f'apad,atrim=end_sample={samples},asetpts=PTS-STARTPTS', '-c:a', 'pcm_f32le', str(stage))
            if args.normalize:
                normal = work / f'norm{i}.wav'
                norm_reports.append(normalized(stage, normal, args))
                stage = normal
            clips.append(stage)
            lengths.append(samples / RATE)
            adjustments.append(adjustment)
        if args.mode == 'microfade':
            fade = args.fade_ms / 1000
            if fade >= min(lengths):
                raise Stop('淡化时长必须小于两段长度。')
            fc = (f'[0:a]afade=t=out:st={lengths[0]-fade:.9f}:d={fade:.9f}:curve=tri[a];'
                  f'[1:a]afade=t=in:st=0:d={fade:.9f}:curve=tri[b];[a][b]concat=n=2:v=0:a=1[out]')
            expected = sum(lengths)
            mapping = {'a_start': 0, 'b_start': lengths[0], 'overlap': 0}
        else:
            ns = round(args.overlap_sec * RATE)
            d = ns / RATE
            if d >= min(lengths):
                raise Stop('交叉淡化时长必须小于每段长度。')
            fc = f'[0:a][1:a]acrossfade=ns={ns}:c1={args.curve}:c2={args.curve}[out]'
            expected = sum(lengths) - d
            mapping = {'a_start': 0, 'b_start': lengths[0] - d, 'overlap': d}
        joined = work / 'joined-float.wav'
        ff(*inp(clips[0]), *inp(clips[1]), '-filter_complex', fc, '-map', '[out]', '-ar', str(RATE), '-c:a', 'pcm_f32le', str(joined))
        actual = duration(info(joined))
        if abs(actual - expected) > 2 / RATE:
            raise Stop(f'PCM时长断言失败：{actual} vs {expected}。')
        m = measure(joined, args.target_lufs, args.true_peak)
        peak = finite(m.get('input_tp'))
        if peak is not None and peak > 0:
            raise Stop('混合后真峰值超过0dBTP，存在削波风险；先降低增益或更换曲线，不输出削波文件。')
        warnings = ['尚未进行真实口播听检；不保证解决音色、底噪或台词逻辑问题。']
        if args.mode == 'overlap':
            warnings.append('时间轴已改变，必须同步调整画面/字幕；本脚本没有修改它们。')
        if peak is not None and peak > args.true_peak:
            warnings.append('真峰值高于所选交付目标，需留出编码余量；不是达标声明。')
        final = work / 'result.wav'
        ff(*inp(joined), '-c:a', 'pcm_s24le', str(final))
        payload = {'status': 'rendered_pending_listening', 'ffmpeg': version, 'inputs': specs, 'mode': args.mode,
                   'sample_rate': RATE, 'channels': ch, 'timeline': mapping, 'expected_duration': expected,
                   'actual_duration': duration(info(final)), 'endpoint_adjustments': adjustments,
                   'normalization': norm_reports, 'output_measurement': measure(final, args.target_lufs, args.true_peak),
                   'warnings': warnings}
        publish(final, out, report, payload)

def remux(args):
    version = available()
    master, audio = local(args.master), local(args.audio)
    if audio.suffix.lower() != '.wav':
        raise Stop('回封装只接受处理后的 PCM WAV，避免再次解码有损中间音轨。')
    ms, au = info(master), info(audio)
    out, report = output_paths(args.output, [master, audio], '.mp4')
    if len(ms['video']) != 1 or au['video']:
        raise Stop('需要单视频轨 master 和纯音频 WAV。')
    vv = ms['video'][0]
    vd = finite(vv.get('duration'))
    starts = [finite(vv.get('start_time')), finite(ms['audio'].get('start_time'))]
    if vd is None or any(x is None or abs(x) > .002 for x in starts):
        raise Stop('master时长/起点不明确或非零；先确认音画时基。')
    ad = duration(au)
    if abs(ad - vd) > 2 / RATE:
        raise Stop(f'WAV与画面长度不一致({ad} vs {vd})；禁止用 -shortest 掩盖偏移。')
    if not args.apply:
        dump({'status': 'plan_only', 'output': str(out), 'copy_video': True, 'audio_seconds': ad})
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='remux_', dir=out.parent) as td:
        temp = Path(td) / 'result.mp4'
        ff(*inp(master), *inp(audio), '-map', '0', '-map', '-0:a', '-map', '1:a:0', '-map_metadata', '0',
           '-map_chapters', '0', '-c', 'copy', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', str(temp))
        new = info(temp)
        nv = finite(new['video'][0].get('duration'))
        na = duration(new)
        if nv is None or abs(nv-vd) > .002 or abs(na-ad) > .030:
            raise Stop('回封装后时长检查失败，不交付成片；检查 AAC 和容器时间戳。')
        new['path'] = str(out)
        payload = {'status': 'remuxed_pending_listening', 'ffmpeg': version, 'inputs': [ms, au], 'output': new,
                   'video_stream_copy': True, 'audio_aac_encoding': 'once_at_delivery',
                   'output_measurement': measure(temp),
                   'warnings': ['请确认 WAV 与 master 来自相同片段顺序；相同时长不能证明内容对应。', '音频重新编码后必须复听接缝、口型和尾部。']}
        publish(temp, out, report, payload)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='cmd', required=True)
    a = subs.add_parser('analyze')
    a.add_argument('a'); a.add_argument('b'); a.add_argument('--json')
    a.set_defaults(func=analyze)
    f = subs.add_parser('fix')
    f.add_argument('a'); f.add_argument('b'); f.add_argument('-o', '--output', required=True)
    f.add_argument('--mode', choices=['microfade', 'overlap'], default='microfade')
    f.add_argument('--fade-ms', type=float, default=5)
    f.add_argument('--overlap-sec', type=float, default=.15)
    f.add_argument('--curve', choices=['tri', 'qsin'], default='tri')
    f.add_argument('--channels', type=int, choices=[1, 2])
    f.add_argument('--normalize', action='store_true')
    f.add_argument('--allow-dynamic', action='store_true')
    f.add_argument('--target-lufs', type=float, default=-16)
    f.add_argument('--true-peak', type=float, default=-1)
    f.add_argument('--allow-shortening', action='store_true')
    f.add_argument('--apply', action='store_true')
    f.set_defaults(func=fix)
    r = subs.add_parser('remux')
    r.add_argument('master'); r.add_argument('audio'); r.add_argument('-o', '--output', required=True)
    r.add_argument('--apply', action='store_true'); r.set_defaults(func=remux)
    args = parser.parse_args()
    try:
        if args.cmd == 'fix':
            bounds = {'fade_ms': (.1, 50), 'overlap_sec': (.001, 5), 'target_lufs': (-70, -5), 'true_peak': (-9, 0)}
            for key, (low, high) in bounds.items():
                val = getattr(args, key)
                if not math.isfinite(val) or not low <= val <= high:
                    raise Stop(f'{key} 必须在 {low} 至 {high} 之间且为有限值。')
        args.func(args)
        return 0
    except (Stop, OSError, ValueError, subprocess.TimeoutExpired) as e:
        print(f'ERROR: {e}', file=sys.stderr)
        return 2

if __name__ == '__main__':
    sys.exit(main())
