"""Render host-authored per-course Python animation. This executes trusted task code.
Module interface: render_frame(t, slot, size) -> PIL.Image; seconds are animation-local.
"""
import argparse
import importlib.util
import json
import math
from pathlib import Path
import subprocess
from course_animation import file_sha256


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--context',required=True);p.add_argument('--id',required=True)
    p.add_argument('--script',required=True);p.add_argument('--out',required=True)
    p.add_argument('--receipt',required=True)
    a=p.parse_args()
    inputs=[Path(a.context).resolve(),Path(a.script).resolve()]
    outputs=[Path(a.out).resolve(),Path(a.receipt).resolve()]
    if len(set(inputs+outputs))!=4:p.error('输入、输出、回执路径必须各不相同')
    ctx=json.loads(Path(a.context).read_text())
    slot=next(s for s in ctx['slots'] if s['id']==a.id)
    duration=slot['duration'];fps=ctx['fps'];size=(ctx['width'],ctx['height'])
    script_hash=file_sha256(a.script)
    spec=importlib.util.spec_from_file_location('course_animation_module',a.script)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    Path(a.out).parent.mkdir(parents=True,exist_ok=True)
    cmd=['ffmpeg','-y','-v','error','-f','rawvideo','-pix_fmt','rgb24','-s',f'{size[0]}x{size[1]}',
         '-r',str(fps),'-i','pipe:0','-an','-c:v','libx264','-pix_fmt','yuv420p','-t',str(duration),a.out]
    proc=subprocess.Popen(cmd,stdin=subprocess.PIPE)
    try:
        for n in range(math.ceil(duration*fps)):
            frame=module.render_frame(n/fps,slot,size)
            if frame.size!=size:raise ValueError('动画帧尺寸不匹配')
            proc.stdin.write(frame.convert('RGB').tobytes())
        proc.stdin.close()
        if proc.wait()!=0:raise RuntimeError('ffmpeg渲染失败')
    except BaseException:
        proc.kill();proc.wait()
        raise
    if script_hash!=file_sha256(a.script):raise ValueError('渲染期间代码发生变化，重新渲染')
    receipt={'id':a.id,'path':str(Path(a.out).resolve()),'media_sha256':file_sha256(a.out),
             'script_path':str(Path(a.script).resolve()),'script_sha256':script_hash,
             'context_sha256':ctx['context_sha256']}
    Path(a.receipt).parent.mkdir(parents=True,exist_ok=True)
    Path(a.receipt).write_text(json.dumps(receipt,ensure_ascii=False,indent=2))
    print(json.dumps(receipt,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
