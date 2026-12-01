# -*- coding: utf-8 -*-
"""最终合成（ffmpeg）：
1) 逐单元标准化后 concat（统一 fps/scale/采样率，避免 concat demuxer 拉长时长）；
   视频片段保留角色台词与场景声音，独立旁白由pipeline base按位置混入；
2) **默认不烧字幕**；仅当调用方显式传入字幕 PNG 时才 overlay（按 enable between 时间窗）；
3) 混入 BGM：压低音量 + sidechaincompress 在人声处自动避让（ducking）+ alimiter 限幅；
4) 首尾黑场淡入淡出，输出 MP4（faststart）。

注意：本环境 ffmpeg 未编译 libass，不能用 ass/subtitles 滤镜，故字幕走 Pillow PNG + overlay。
"""
import subprocess


def _run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr)
    return r.stdout


def concat_units(unit_paths, out_path, fps=24, w=1920, h=1080):
    """把多个视频单元标准化并拼接（含各自人声轨，旁白另由混音步骤加入）。"""
    cmd = ["ffmpeg", "-y", "-v", "error"]
    for p in unit_paths:
        cmd += ["-i", p]
    n = len(unit_paths)
    fc = ""
    for i in range(n):
        fc += (f"[{i}:v]fps={fps},scale={w}:{h},format=yuv420p,setpts=PTS-STARTPTS[v{i}];"
               f"[{i}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
               f"asetpts=PTS-STARTPTS[a{i}];")
    joins = "".join(f"[v{i}][a{i}]" for i in range(n))
    fc += f"{joins}concat=n={n}:v=1:a=1[v][a]"
    cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "48000", out_path]
    _run(cmd)
    print(f"[compose] concat 完成 -> {out_path}")
    return out_path


def plan_scene_blocks(segments, dissolve=0.8):
    from timeline import plan_timeline
    return plan_timeline(segments, dissolve)


def concat_scene_segments(segments, out_path, dissolve=0.8, fps=24, w=1920, h=1080):
    """同场景硬切、异场景叠化地拼接场景片段（后期 ffmpeg，含各自人声、独立旁白另行加入）。

    流程：去重输入文件 → 每片段 trim 标准化 → 同场景块内 concat →
    块间 xfade（视频）+ acrossfade（音频，同 d 保证音画同步）。
    """
    plan = plan_scene_blocks(segments, dissolve=dissolve)
    unique_paths, file_index = [], {}
    for seg in segments:
        p = seg["path"]
        if p not in file_index:
            file_index[p] = len(unique_paths)
            unique_paths.append(p)
    cmd = ["ffmpeg", "-y", "-v", "error"]
    for p in unique_paths:
        cmd += ["-i", p]
    fc = []
    for i, seg in enumerate(segments):
        fi = file_index[seg["path"]]
        s, e = float(seg["start"]), float(seg["end"])
        fc.append(f"[{fi}:v]trim=start={s}:end={e},setpts=PTS-STARTPTS,fps={fps},"
                  f"scale={w}:{h},setsar=1,format=yuv420p,settb=AVTB[sv{i}]")
        fc.append(f"[{fi}:a]atrim=start={s}:end={e},asetpts=PTS-STARTPTS,aresample=48000,"
                  f"aformat=sample_fmts=fltp:channel_layouts=stereo[sa{i}]")
    for k, b in enumerate(plan["blocks"]):
        idxs = b["seg_indexes"]
        fc.append(f"{''.join(f'[sv{i}]' for i in idxs)}concat=n={len(idxs)}:v=1:a=0[bv{k}]")
        fc.append(f"{''.join(f'[sa{i}]' for i in idxs)}concat=n={len(idxs)}:v=0:a=1[ba{k}]")
    cur_v, cur_a = "bv0", "ba0"
    for k in range(1, len(plan["blocks"])):
        off = plan["video_offsets"][k - 1]
        d = plan["transitions"][k - 1]
        last = k == len(plan["blocks"]) - 1
        out_v, out_a = ("vout", "aout") if last else (f"xv{k}", f"xa{k}")
        if d > 0:
            fc.append(f"[{cur_v}][bv{k}]xfade=transition=fade:duration={d}:offset={off}[{out_v}]")
            fc.append(f"[{cur_a}][ba{k}]acrossfade=d={d}:c1=tri:c2=tri[{out_a}]")
        else:
            fc.append(f"[{cur_v}][bv{k}]concat=n=2:v=1:a=0[{out_v}]")
            fc.append(f"[{cur_a}][ba{k}]concat=n=2:v=0:a=1[{out_a}]")
        cur_v, cur_a = out_v, out_a
    cmd += ["-filter_complex", ";".join(fc),
            "-map", f"[{cur_v}]", "-map", f"[{cur_a}]",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps),
            "-c:a", "aac", "-ar", "48000", "-movflags", "+faststart", out_path]
    _run(cmd)
    print(f"[compose] 场景叠化拼接完成（{len(plan['blocks'])} 场景块）-> {out_path}")
    return out_path


def compose(base_video, subtitle_pngs=None, subtitle_times=None, duration=None,
            out_path=None, bgm=None, bgm_volume=0.55, fade_in=0.6, fade_out=0.6,
            fps=24, duck_threshold=0.022, duck_ratio=10,
            duck_attack=20, duck_release=350, limit=0.96, voice_gain=1.0,
            duck_windows=None, duck_volume=0.12):
    """混音 + 淡入淡出（默认无字幕），导出最终 MP4；显式传入字幕时一并烧录。
    :param subtitle_pngs: 字幕 PNG 路径列表（与 subtitle_times 等长）；
        None 或空列表 → 不叠加任何字幕。
    :param subtitle_times: [(start,end), ...]
    :param bgm: 背景音乐路径；None 则不加 BGM
    :param duck_windows: 旁白时间窗 [(start,end), ...]；给定后 BGM 在这些窗口
        精确压到 duck_volume（比 sidechaincompress 更可靠，适合旁白本身偏轻）；
        None 时退回 sidechaincompress 自动避让。
    """
    subtitle_pngs = subtitle_pngs or []
    subtitle_times = subtitle_times or []
    if len(subtitle_pngs) != len(subtitle_times):
        raise ValueError("字幕 PNG 数量与时间窗数量不一致")
    n = len(subtitle_pngs)
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", base_video]
    for p in subtitle_pngs:
        cmd += ["-i", p]
    if bgm:
        cmd += ["-i", bgm]
    bgm_idx = n + 1

    if duration is None or duration <= 0 or not out_path:
        raise ValueError("必须提供正数实际时长及输出路径")
    fade_in, fade_out = min(fade_in, duration/2), min(fade_out, duration/2)
    fade_out_st = duration - fade_out
    f = [f"[0:v]fade=t=in:st=0:d={fade_in},"
         f"fade=t=out:st={fade_out_st:.2f}:d={fade_out}[base]"]
    prev = "base"
    for i in range(n):
        s, e = subtitle_times[i]
        f.append(f"[{i+1}:v]format=rgba[sn{i}]")
        f.append(f"[{prev}][sn{i}]overlay=0:0:enable='between(t,{s},{e})'[v{i}]")
        prev = f"v{i}"

    if bgm:
        if duck_windows:
            # 精确时间窗 ducking：旁白窗口 BGM 压到 duck_volume，其余 bgm_volume
            cond = "+".join(f"between(t,{s},{e})" for s, e in duck_windows)
            f.append(f"[0:a]volume={voice_gain}[voice]")
            f.append(f"[{bgm_idx}:a]volume='if({cond},{duck_volume},{bgm_volume})':"
                     f"eval=frame,atrim=0:{duration},asetpts=N/SR/TB[bgmd]")
            f.append("[voice][bgmd]amix=inputs=2:duration=first:dropout_transition=0:"
                     "normalize=0[mix]")
        else:
            f.append(f"[0:a]volume={voice_gain},asplit=2[voice][sc]")
            f.append(f"[{bgm_idx}:a]volume={bgm_volume},atrim=0:{duration},"
                     f"asetpts=N/SR/TB[bgm0]")
            f.append(f"[bgm0][sc]sidechaincompress=threshold={duck_threshold}:"
                     f"ratio={duck_ratio}:attack={duck_attack}:release={duck_release}[bgmd]")
            f.append("[voice][bgmd]amix=inputs=2:duration=first:dropout_transition=0:"
                     "normalize=0[mix]")
    else:
        f.append(f"[0:a]volume={voice_gain}[mix]")
    f.append(f"[mix]alimiter=limit={limit}[a]")

    cmd += ["-filter_complex", ";".join(f),
            "-map", f"[{prev}]", "-map", "[a]",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps),
            "-c:a", "aac", "-ar", "48000", "-movflags", "+faststart",
            "-t", str(duration), out_path]
    _run(cmd)
    print(f"[compose] 最终成片 -> {out_path}")
    return out_path


