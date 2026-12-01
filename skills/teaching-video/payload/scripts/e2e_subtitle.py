# -*- coding: utf-8 -*-
"""端到端合成（点⑥参考实现）：默认无字幕；显式要求时全自动产出中英双行字幕。

用法（系统 python3，需 Pillow；转写自动调用 third_party 独立 venv）：
  # 默认：不烧字幕；逐段和最终人声校验由 pipeline 强制执行
  python3 e2e_subtitle.py <最终视频/音轨> [--out 输出.mp4] [--bgm 音乐.mp3]

  # 提示词明确要求加字幕时：--subtitles 全自动走 离线 STT → 翻译 → 中英双行 → overlay
  python3 e2e_subtitle.py <底.mp4> --subtitles [--model medium]
      [--prompt "领域术语"] [--bgm 音乐.mp3]

说明：
  - 字幕默认关闭：没有 --subtitles（及 ENABLE_SUBTITLES=1）时，即使环境里存在
    STT 模型也不会转写或叠加任何文字。
  - 一旦开启字幕，固定全自动输出中英双行：中文在上（Medium 48px）、英文在下
    （Regular 42px）；英文由 translate.py 自动翻译产生，无任何手动开关或单排选项。
  - 翻译后端为工程接入点（Coze LLM 节点 / TRANSLATE_CMD 命令 / 函数注入），
    只发送文本、不发送媒体；不硬编码密钥。
  - 输入作为「底」（含最终音轨）；真实流水线里「底」是 concat 后的无字幕画面，
    字幕一律后期合成，画面内不出现文字。
  - 转写阶段完全离线（无云 API / Key / 上传媒体）。
"""
import os
import sys
import argparse
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config
import local_stt
import render_subtitles
import translate
from compose import compose

HERE = os.path.dirname(os.path.abspath(__file__))
VENV_PY = os.path.abspath(os.path.join(HERE, "..", "assets", "third_party", "stt-main", "venv", "bin", "python"))


def video_duration(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", path],
        capture_output=True, text=True)
    return float(r.stdout.strip())


def run(media, out, subtitles=False, model="medium", prompt=None,
        bgm=None, translate_backend=None, language="auto"):
    duration = video_duration(media)

    if not subtitles:
        # 默认路径：无 STT、无字幕，直接混音 + 淡入淡出
        print("[e2e] 句级字幕关闭，保留原视频。")
        compose(media, duration=duration, out_path=out, bgm=bgm)
        print(f"[e2e] 完成 -> {out}")
        return out

    work = os.path.join(os.path.dirname(out), "_subwork_" + os.path.splitext(os.path.basename(media))[0])
    png_dir = os.path.join(work, "png")
    os.makedirs(png_dir, exist_ok=True)

    # 1) 离线转写（独立 venv），产出 review SRT
    cmd = [VENV_PY, os.path.join(HERE, "local_stt.py"), media,
           "--model", model, "--out-dir", work, "--language", language]
    if prompt:
        cmd += ["--prompt", prompt]
    print("[e2e] 已显式开启字幕，离线转写中 ...")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-1000:]); print(r.stderr[-1000:])
        raise RuntimeError("离线转写失败")
    stem = os.path.splitext(os.path.basename(media))[0]
    review_srt = os.path.join(work, f"{stem}.review.srt")

    # 2) 读 SRT → 自动翻译（固定中英双行，无手动选项）
    cues = local_stt.parse_srt(review_srt)
    zh_texts = [c["text"] for c in cues]
    print("[e2e] 自动翻译中文字幕 → 英文 ...")
    import json
    metadata = json.load(open(os.path.join(work, f"{stem}.words.json")))
    if metadata.get("language") != "zh":
        raise ValueError("中英双行字幕工具仅支持已识别为中文的音轨；英语/其他语言需宿主按实际语言提供 zh/en 双语字幕")
    en_texts = translate.translate_batch(zh_texts, backend=translate_backend)
    subs = local_stt.to_render_subs(cues, en_texts=en_texts)

    # 3) 渲染并合成
    times_path = os.path.join(work, "times.json")
    render_subtitles.render_all(subs, png_dir, times_path)
    pngs = [os.path.join(png_dir, f"sub_{i:02d}.png") for i in range(len(subs))]
    times = [(s["start"], s["end"]) for s in subs]
    compose(media, pngs, times, duration, out, bgm=bgm)
    print(f"[e2e] 完成 -> {out}")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("media")
    ap.add_argument("--out", default=None)
    ap.add_argument("--subtitles", action="store_true",
                    help="显式开启字幕；默认不烧录任何字幕")
    ap.add_argument("--model", default="medium")
    ap.add_argument("--prompt", default=None)
    ap.add_argument("--bgm", default=None)
    a = ap.parse_args()
    subtitles = a.subtitles or config.SUBTITLES_ENABLED
    out = a.out or os.path.join(
        os.path.dirname(os.path.abspath(a.media)),
        os.path.splitext(os.path.basename(a.media))[0] + "_成片.mp4")
    run(a.media, out, subtitles=subtitles, model=a.model, prompt=a.prompt, bgm=a.bgm)
