# -*- coding: utf-8 -*-
"""离线字幕识别与时间轴适配层（STT / faster-whisper）。

定位：点⑥字幕链路的「识别 → 切分 → 时间轴」后端。
  - 输入：最终剪辑用的音轨（wav/mp3/m4a），或从最终视频抽出的音轨（mp4/mov）。
  - 转写：本地 faster-whisper（即 jianchang512/stt 底层所用模型），开启词级时间戳。
  - 产出：
      <stem>.asr.raw.srt   原始 segment 转写（模型原样，仅去空白）
      <stem>.words.json    词级时间戳（含 start/end/probability）
      <stem>.review.srt    按词级边界切分的待校对字幕
  - 返回：cues = [{"start","end","text","words"}]，可经 to_render_subs 交给现有渲染。

边界（不做）：
  - 不渲染 PNG（样式仍走 render_subtitles.py，字体/字号/颜色/位置一律不改）。
  - 不做剪辑、不混 BGM、不碰画面。
  - 不接云 API、不需要 Key、不上传媒体；正式转写严格离线。

与原始 STT（start.py）的两处关键差异：
  1. transcribe 显式传 word_timestamps=True（原始 STT 只用 segment 级 start/end）。
  2. 不做「纯标点/纯数字/长度≤1」过滤——教学场景的 "3"、"1/2"、"A" 是有效字幕。
"""
import os
import re
import json
import shutil
import subprocess
import tempfile

# 严格离线：模型只从本地目录取，禁止任何 HF Hub 联网解析/下载。
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

# faster_whisper 仅在转写时（_load_model）延迟导入，使本模块的切分/对接函数
# 也能在未安装 faster_whisper 的解释器（如渲染/合成所用系统 Python）中使用。

# ---------------------------------------------------------------------------
# 可调切分参数（均可在调用时覆盖；不动任何视觉样式）
# ---------------------------------------------------------------------------
DEFAULT_SPLIT = {
    "max_chars": 18,          # 单条字幕最大字符数（中文按字计）
    "max_duration": 7.0,      # 单条最大时长（秒）
    "min_duration": 1.0,      # 目标最短显示时长（秒，过短则向后延展，避免一闪而过）
    "hard_min_dur": 0.5,      # 与相邻冲突时，可接受的最短显示下限（秒）
    "min_gap": 0.03,          # 相邻字幕最小间隔（秒，约1帧；对齐 libse 24ms 并留余量）
    "gap_split": 0.45,        # 词间停顿超过此值 → 优先在此断句
    "hard_gap": 1.2,          # 词间停顿超过此值 → 强制断句
    # 句末标点（强制断句）与句中标点（允许断句）
    "end_punct": "。！？!?…；;",
    "mid_punct": "，、,：: ",
}

# 第三方根目录（STT 源码 / venv / models 均在此）
_THIRD_PARTY = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "assets", "third_party", "stt-main"))
DEFAULT_MODELS_DIR = os.path.join(_THIRD_PARTY, "models")


# ---------------------------------------------------------------------------
# 音频准备：ffmpeg 转 16kHz 单声道 wav（与 STT upload 逻辑一致）
# ---------------------------------------------------------------------------
def to_wav16k(media_path, work_dir=None):
    """把任意音/视频转成 16kHz 单声道 wav；返回 wav 路径。"""
    if not os.path.exists(media_path):
        raise FileNotFoundError(media_path)
    work_dir = work_dir or tempfile.mkdtemp(prefix="stt-")
    wav = os.path.join(work_dir, "input_16k.wav")
    cmd = ["ffmpeg", "-y", "-i", media_path, "-ar", "16000", "-ac", "1", wav]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(wav):
        raise RuntimeError(f"ffmpeg 转码失败: {r.stderr[-500:]}")
    return wav


def _load_model(model_name, models_dir, device="cpu", compute_type="default"):
    """从本地缓存加载模型；模型缺失时给出明确离线报错，不静默联网。"""
    from faster_whisper import WhisperModel
    if not os.path.isdir(models_dir):
        raise FileNotFoundError(
            f"本地模型目录不存在: {models_dir}；请先在联网环境预下载模型。")
    try:
        return WhisperModel(model_name, device=device, compute_type=compute_type,
                            download_root=models_dir)
    except Exception as e:
        raise RuntimeError(
            f"加载本地模型 '{model_name}' 失败（离线状态不会自动下载）: {e}")


# ---------------------------------------------------------------------------
# 转写
# ---------------------------------------------------------------------------
def transcribe(media_path, model_name="medium", models_dir=DEFAULT_MODELS_DIR,
               out_dir=None, language="zh", initial_prompt=None,
               device="cpu", split=None, work_dir=None):
    """离线转写并产出三份文件；返回 cues。

    media_path     : 最终音轨，或含音轨的最终视频
    model_name     : faster-whisper 模型（tiny/base/small/medium/large-v3 ...）
    models_dir     : 本地模型缓存目录（预下载位置）
    initial_prompt : 领域术语/专有名词提示（不强制塞入整份脚本）
    """
    split = {**DEFAULT_SPLIT, **(split or {})}
    stem = os.path.splitext(os.path.basename(media_path))[0]
    out_dir = out_dir or os.path.dirname(os.path.abspath(media_path))
    os.makedirs(out_dir, exist_ok=True)

    wav = to_wav16k(media_path, work_dir)
    model = _load_model(model_name, models_dir, device=device)

    # 关键修复 1：word_timestamps=True（原始 STT 未开启）
    segments, info = model.transcribe(
        wav,
        beam_size=5,
        best_of=5,
        vad_filter=True,
        condition_on_previous_text=False,
        word_timestamps=True,
        language=language if language and language != "auto" else None,
        initial_prompt=initial_prompt,
    )

    raw_segments, seg_words = [], []
    for seg in segments:
        words = []
        for w in (seg.words or []):
            if w.word is None or w.start is None or w.end is None:
                continue
            words.append({
                "word": w.word,
                "start": round(float(w.start), 3),
                "end": round(float(w.end), 3),
                "probability": round(float(w.probability), 3),
            })
        text = seg.text.strip()
        # 关键修复 2：不做数字/单字符过滤。任何非空 segment 都保留。
        if text:
            raw_segments.append({
                "start": round(float(seg.start), 3),
                "end": round(float(seg.end), 3),
                "text": text,
            })
            seg_words.append(words)

    all_words = [w for ws in seg_words for w in ws]

    # 1) 原始 segment SRT
    raw_srt = os.path.join(out_dir, f"{stem}.asr.raw.srt")
    _write_srt(raw_srt, [
        {"start": s["start"], "end": s["end"], "text": s["text"]} for s in raw_segments])

    # 2) 词级时间戳 JSON
    words_json = os.path.join(out_dir, f"{stem}.words.json")
    json.dump({
        "model": model_name,
        "language": getattr(info, "language", language),
        "duration": round(float(info.duration), 3),
        "segments": raw_segments,
        "words": all_words,
    }, open(words_json, "w"), ensure_ascii=False, indent=2)

    # 3) 按词级边界切分 → 待校对 SRT
    cues = build_cues(seg_words, split)
    review_srt = os.path.join(out_dir, f"{stem}.review.srt")
    _write_srt(review_srt, cues)

    print(f"[stt] 模型={model_name} 原始段={len(raw_segments)} 切分字幕={len(cues)}")
    print(f"[stt] 原始: {raw_srt}")
    print(f"[stt] 词级: {words_json}")
    print(f"[stt] 待校: {review_srt}")
    return cues


# ---------------------------------------------------------------------------
# 词级边界 → 字幕条（不按字数摊分，不用分镜预估；严格使用真实词边界）
# ---------------------------------------------------------------------------
def build_cues(seg_words, split=None):
    """根据词级时间戳、停顿、标点与 segment 边界切分字幕条。

    seg_words : [[word, ...], [word, ...], ...] 每个子列表是一个 segment 的词。
    segment 边界是 faster-whisper 按语义/停顿给出的断句，默认在此强制断条；
    segment 内部再按句末标点、硬停顿、长度/时长上限细分。
    """
    split = {**DEFAULT_SPLIT, **(split or {})}
    if not seg_words:
        return []

    cues, cur = [], []

    def flush():
        if not cur:
            return
        text = "".join(w["word"] for w in cur).strip()
        # 关键修复：单字符/纯数字也保留（不做长度/数字过滤）
        if text:
            cues.append({
                "start": cur[0]["start"],
                "end": cur[-1]["end"],
                "text": text,
                "words": [dict(w) for w in cur],
            })
        cur.clear()

    for ws in seg_words:
        for i, w in enumerate(ws):
            cur.append(w)
            text = "".join(x["word"] for x in cur).strip()
            nxt = ws[i + 1] if i + 1 < len(ws) else None
            gap = (nxt["start"] - w["end"]) if nxt else 0.0
            last_char = w["word"].strip()[-1:] if w["word"].strip() else ""

            must_break = False
            prefer_break = False
            if gap >= split["hard_gap"]:
                must_break = True
            elif last_char in split["end_punct"]:
                must_break = True
            elif gap >= split["gap_split"]:
                prefer_break = True
            elif last_char in split["mid_punct"]:
                prefer_break = True

            # 长度/时长达到上限：强制或优先断
            dur = cur[-1]["end"] - cur[0]["start"]
            if len(text) >= split["max_chars"] or dur >= split["max_duration"]:
                must_break = True

            if must_break:
                flush()
            elif prefer_break and len(text) >= 4:
                # 太短的片段不因停顿/逗号断开，避免零碎
                flush()
        # segment 边界：强制断条
        flush()

    flush()

    # 时间轴后处理：补齐最短显示、保证相邻最小间隔（不重叠、不改起点）
    return finalize_cues(cues, split)


def finalize_cues(cues, split=None):
    """字幕后处理：补齐最短显示时长、保证相邻最小间隔。
    冲突时优先级：不重叠 > hard_min_dur（最短显示下限）> min_gap（最小间隔）> min_duration。
    """
    split = {**DEFAULT_SPLIT, **(split or {})}
    n = len(cues)
    min_gap = split["min_gap"]
    min_dur = split["min_duration"]
    hard_min = split["hard_min_dur"]

    # 1) 向后延长短字幕（不侵入下一条 start - min_gap）
    for i, c in enumerate(cues):
        if c["end"] - c["start"] < min_dur:
            upper = (cues[i + 1]["start"] - min_gap) if i + 1 < n else c["start"] + min_dur
            target = c["start"] + min_dur
            c["end"] = round(min(target, max(c["end"], upper)), 3)

    # 2) 相邻强制最小间隔（缩短前一条，保证不低于 hard_min_dur）
    for i in range(n - 1):
        if cues[i + 1]["start"] - cues[i]["end"] < min_gap:
            cand = cues[i + 1]["start"] - min_gap
            if cand - cues[i]["start"] >= hard_min:
                cues[i]["end"] = round(cand, 3)
    return cues


# ---------------------------------------------------------------------------
# 对接渲染（render_subtitles.py）：只给文本/时间，视觉样式全部由 config.py +
# render_subtitles.py 定义（中文在上、英文在下，近白+描边+极轻阴影）。
# ---------------------------------------------------------------------------
def to_render_subs(cues, en_texts=None):
    """把 cues 转成 render_subtitles 所需 SUBS 结构。

    en_texts : None → 仅中文单排；
               list → 与 cues 逐条对齐的英文文本，组成中文在上、英文在下的
               双语字幕（条数不一致时按位置对齐，缺失的留空）。
    """
    subs = []
    for i, c in enumerate(cues):
        sub = {"start": c["start"], "end": c["end"], "zh": c["text"]}
        if en_texts and i < len(en_texts) and en_texts[i].strip():
            sub["en"] = en_texts[i].strip()
        subs.append(sub)
    return subs


# ---------------------------------------------------------------------------
# SRT 写入
# ---------------------------------------------------------------------------
def _fmt_ts(t):
    if t < 0:
        t = 0.0
    h = int(t // 3600); t -= h * 3600
    m = int(t // 60); t -= m * 60
    s = int(t); ms = int(round((t - s) * 1000))
    if ms == 1000:
        s += 1; ms = 0
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _write_srt(path, cues):
    with open(path, "w", encoding="utf-8") as f:
        for i, c in enumerate(cues, 1):
            f.write(f"{i}\n{_fmt_ts(c['start'])} --> {_fmt_ts(c['end'])}\n{c['text']}\n\n")


def parse_srt(path):
    """解析 SRT 为 cues：[{"start","end","text"}]（供渲染/合成读取）。"""
    content = open(path, encoding="utf-8").read()
    blocks = re.split(r"\n\s*\n", content.strip())
    cues = []
    for b in blocks:
        lines = [l for l in b.split("\n") if l.strip()]
        if len(lines) < 2:
            continue
        m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)",
                     lines[1] if not lines[0].isdigit() else lines[1])
        if not m:
            # 形如 "序号\n时间轴\n文本"
            tl = lines[1] if len(lines) > 1 else lines[0]
            m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", tl)
            text = "\n".join(lines[2:]) if len(lines) > 2 else ""
        else:
            text = "\n".join(lines[2:])
        g = [int(x) for x in m.groups()]
        st = g[0]*3600 + g[1]*60 + g[2] + g[3]/1000
        en = g[4]*3600 + g[5]*60 + g[6] + g[7]/1000
        cues.append({"start": round(st, 3), "end": round(en, 3), "text": text.strip()})
    return cues


# ---------------------------------------------------------------------------
# CLI：python local_stt.py <最终音轨/视频> [--model medium] [--prompt 术语]
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="离线 STT 字幕识别与时间轴")
    ap.add_argument("media", help="最终音轨，或含音轨的最终视频")
    ap.add_argument("--model", default="medium")
    ap.add_argument("--models-dir", default=DEFAULT_MODELS_DIR)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--language", default="zh")
    ap.add_argument("--prompt", default=None, help="术语/专有名词提示")
    ap.add_argument("--device", default="cpu")
    a = ap.parse_args()
    transcribe(a.media, model_name=a.model, models_dir=a.models_dir,
               out_dir=a.out_dir, language=a.language,
               initial_prompt=a.prompt, device=a.device)
