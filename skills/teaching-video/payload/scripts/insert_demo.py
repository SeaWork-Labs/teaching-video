#!/usr/bin/env python3
"""Overlay a precise demo with short alpha transitions; retain base timing/audio."""
import argparse
import json
import math
import subprocess
from pathlib import Path


def probe(path):
    return json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(path)]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base', required=True)
    p.add_argument('--demo', required=True)
    p.add_argument('--start', required=True, type=float)
    p.add_argument('--fade', default=0.4, type=float)
    p.add_argument('--out', required=True)
    a = p.parse_args()
    b, d = probe(a.base), probe(a.demo)
    length = float(b['format']['duration'])
    ds = next(s for s in d['streams'] if s['codec_type'] == 'video')
    demo_length = float(ds.get('duration', d['format']['duration']))
    bs = next(s for s in b['streams'] if s['codec_type'] == 'video')
    if not all(math.isfinite(v) for v in (a.start, a.fade, length, demo_length)):
        p.error('times must be finite')
    if a.start < 0 or a.fade <= 0 or demo_length <= 2 * a.fade or a.start + demo_length > length + 0.05:
        p.error('demo/fade must fit inside base; do not extend the timeline')
    out = Path(a.out)
    if out.resolve() in (Path(a.base).resolve(), Path(a.demo).resolve()):
        p.error('output must differ from both inputs')
    out.parent.mkdir(parents=True, exist_ok=True)
    w, h = bs['width'], bs['height']
    fc = (f'[1:v]setpts=PTS-STARTPTS,scale={w}:{h},format=yuva420p,'
          f'fade=t=in:st=0:d={a.fade}:alpha=1,'
          f'fade=t=out:st={demo_length-a.fade}:d={a.fade}:alpha=1,'
          f'setpts=PTS+{a.start}/TB[d];'
          f'[0:v][d]overlay=0:0:eof_action=pass:repeatlast=0[v]')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', a.base, '-i', a.demo,
                    '-filter_complex', fc, '-map', '[v]', '-map', '0:a?',
                    '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p',
                    '-c:a', 'copy', '-t', str(length), '-movflags', '+faststart', str(out)], check=True)
    print(json.dumps({'output': str(out), 'start': a.start, 'end': a.start+demo_length,
                      'fade_seconds': a.fade, 'audio': 'base stream copied',
                      'limit': 'Does not verify narrative continuity or event-to-speech alignment.'}))


if __name__ == '__main__':
    main()
