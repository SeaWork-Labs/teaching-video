#!/usr/bin/env python3
"""Render silent, deterministic teaching inserts. No speech/physics QA claim.

python scripts/render_teaching_demo.py symmetry --output fold.mp4
python scripts/render_teaching_demo.py inertia --output inertia.mp4
Timing and model assumptions are written next to the video in .json.
"""
from functools import lru_cache
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720

@lru_cache(maxsize=16)
def font(size):
    candidates = [
        os.environ.get("TEACHING_DEMO_CJK_FONT", ""),
        '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
        '/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc',
        '/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf',
        '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
        '/System/Library/Fonts/PingFang.ttc',
        '/System/Library/Fonts/STHeiti Medium.ttc',
    ]
    for path in candidates:
        if path and Path(path).is_file():
            return ImageFont.truetype(path, size)
    raise RuntimeError('CJK font unavailable; supply a Noto CJK font before rendering.')

def symmetry_state(t, fold_start=3, fold_end=9):
    # Left half rotates around the vertical axis; orthographic projection.
    a = min(1, max(0, (t - fold_start) / (fold_end-fold_start))) * math.pi
    return a

def symmetry(t, fold_start=3, fold_end=9):
    im = Image.new('RGB', (W,H), '#f7f5ec')
    d = ImageDraw.Draw(im)
    title = '沿一条直线对折' if t < fold_end else '两边完全重合'
    d.text((70,48), title, font=font(42), fill='#15394b')
    # One exact mirrored polygon. The left half is the rotating flap.
    half = [(640,190),(710,220),(830,330),(780,490),(640,550)]
    d.polygon(half, fill='#8bc8dc', outline='#23647e', width=5)
    a = symmetry_state(t, fold_start, fold_end)
    flap = [(640 - (x-640)*math.cos(a), y) for x,y in half]
    d.polygon(flap, fill='#f6b75d', outline='#b96925', width=5)
    for y in range(170,575,24):
        d.line((640,y,640,y+12), fill='#293e54', width=3)
    d.text((70,635), '固定折痕，一半绕折痕翻到另一半上。',font=font(29),fill='#15394b')
    return im

def inertia_state(t, stop_at=5, slide_seconds=2.4):
    # Ideal short collision at stop_at. Block then slows through kinetic friction.
    # Block position stays continuous and receives no horizontal collision impulse.
    if t < 2:
        cx = 100 + 25*t*t
        bx = cx+190
    elif t < stop_at:
        cx = 200+100*(t-2)
        bx = cx+190
    else:
        cx = 200+100*(stop_at-2)
        dt=min(t-stop_at,slide_seconds)
        bx=cx+190+100*dt-0.5*(100/slide_seconds)*dt*dt
    return cx,bx

def inertia(t, stop_at=5, slide_seconds=2.4):
    im=Image.new('RGB',(W,H),'#eff5f8'); d=ImageDraw.Draw(im)
    cx,bx=inertia_state(t, stop_at, slide_seconds)
    title=('外力推动小车和木块' if t<2 else
           '小车和木块一起向右运动' if t<stop_at else
           '小车停下，木块继续向前')
    d.text((70,48),title,font=font(40),fill='#15394b')
    d.line((60,505,1220,505),fill='#516b7b',width=5)
    # Stop sits below the deck. It contacts the chassis, never the block.
    stop_x=200+100*(stop_at-2)+420
    d.rectangle((stop_x,425,stop_x+24,502),fill='#b75145')
    d.rounded_rectangle((cx,412,cx+420,453),radius=7,fill='#3c8cba')
    for wx in (cx+70,cx+350):
        d.ellipse((wx-24,455,wx+24,503),fill='#30485c')
    d.rectangle((bx,348,bx+80,411),fill='#bc814e',outline='#74471f',width=4)
    if t<2:
        d.line((cx-65,437,cx-5,437),fill='#cc4c3c',width=6)
        d.polygon([(cx-5,437),(cx-23,426),(cx-23,448)],fill='#cc4c3c')
    elif stop_at<=t<stop_at+slide_seconds:
        d.line((bx+40,323,bx+100,323),fill='#dc772a',width=5)
        d.polygon([(bx+100,323),(bx+83,314),(bx+83,332)],fill='#dc772a')
    d.text((70,590),'示意：小车遇挡停下；木块受摩擦逐渐减速。',font=font(27),fill='#15394b')
    d.text((70,635),'木块为什么还会向前运动？',font=font(30),fill='#15394b')
    return im

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('kind',choices=['symmetry','inertia'])
    ap.add_argument('--output',required=True)
    ap.add_argument('--fps',type=int,default=24)
    ap.add_argument('--font',help='Absolute path to an installed CJK font')
    ap.add_argument('--fold-start',type=float,default=3)
    ap.add_argument('--fold-end',type=float,default=9)
    ap.add_argument('--stop-at',type=float,default=5)
    ap.add_argument('--slide-seconds',type=float,default=2.4)
    args=ap.parse_args()
    if not 1<=args.fps<=60:
        ap.error('fps must be 1..60')
    if not 0<=args.fold_start<args.fold_end<=11:
        ap.error('fold timing must satisfy 0 <= start < end <= 11')
    if not 2.1<=args.stop_at<=7.5 or not 0.4<=args.slide_seconds<=3:
        ap.error('stop-at must be 2.1..7.5; slide-seconds must be 0.4..3')
    if args.font:
        os.environ['TEACHING_DEMO_CJK_FONT']=args.font
    font(30)  # Fail before starting ffmpeg if no Chinese font is usable.
    duration=12
    output=Path(args.output); output.parent.mkdir(parents=True,exist_ok=True)
    render=(lambda t:symmetry(t,args.fold_start,args.fold_end)) if args.kind=='symmetry' else (lambda t:inertia(t,args.stop_at,args.slide_seconds))
    cmd=['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24',
         '-s',f'{W}x{H}','-r',str(args.fps),'-i','pipe:0','-an',
         '-c:v','libx264','-preset','fast','-crf','20','-pix_fmt','yuv420p',str(output)]
    p=subprocess.Popen(cmd,stdin=subprocess.PIPE)
    try:
        for n in range(duration*args.fps):
            p.stdin.write(render(n/args.fps).tobytes())
    finally:
        p.stdin.close()
    if p.wait()!=0:
        raise RuntimeError('ffmpeg failed')
    meta={'kind':args.kind,'duration':duration,'fps':args.fps,'audio':False,
          'parameters':{'fold_start':args.fold_start,'fold_end':args.fold_end,'stop_at':args.stop_at,'slide_seconds':args.slide_seconds},
          'use':'Silent insert; align a recorded narration separately, or use as visual layer over generated audio. Never claim listening verified.',
          'timing':({f'0-{args.fold_start}':'flat mirrored halves',f'{args.fold_start}-{args.fold_end}':'rotate one half about fixed crease',f'{args.fold_end}-12':'exact overlap'}
                    if args.kind=='symmetry' else {'0-2':'external push',f'2-{args.stop_at}':'constant velocity',str(args.stop_at):'cart collides with stop',f'{args.stop_at}-{args.stop_at+args.slide_seconds}':'block moves forward and slows through friction',f'{args.stop_at+args.slide_seconds}-12':'question hold'}),
          'assumptions':('orthographic projection of a rigid planar fold' if args.kind=='symmetry' else 'ideal brief cart collision; horizontal deck; no impulse to block; constant kinetic friction after stop; not a quantitative experiment')}
    output.with_suffix('.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2))
    print(output.resolve())

if __name__=='__main__':
    main()
