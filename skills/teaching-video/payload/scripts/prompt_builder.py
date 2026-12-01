# -*- coding: utf-8 -*-
"""九段式视频提示词：角色台词随视频生成，旁白由独立音频工具生成。"""

import re
import math
from generation_profile import LIMITS
from style_presets import group_style, wrap_block, validate_prompt_style

NL = "\n"

VOICE_REF_LINE_DEFAULT = "不生成旁白、画外解说或朗读；旁白由后期加入。"


def _warn_line(text):
    return text if text.lstrip().startswith("⚠️") else f"⚠️{text}"


def _storyboard(group):
    """第 4 段：用组内整数秒边界给每个分镜加时间戳前缀，并附该镜头人声全文。"""
    lines = []
    bounds = group["boundaries"]
    for i, shot in enumerate(group["shots"]):
        a, b = bounds[i], bounds[i + 1]
        block = shot["block"].strip()
        lines.append(f"{a}-{b}s：{block}")
        if shot.get("teaching_hold_reason"):
            lines.append("  教学长镜头目的：" + str(shot["teaching_hold_reason"]))
            motion = shot.get("motion_plan", {})
            lines.append("  摄像机：" + str(motion.get("camera", "")))
            lines.append("  位置固定的对象：" + str(motion.get("fixed_objects", "")))
            for beat in motion.get("beats", []):
                lines.append(f"  动作进程（{beat['start']:g}至{beat['end']:g}秒）：{beat['visible_change']}")
        windows = shot.get("voice_windows", [])
        for j, v in enumerate(shot.get("voice_lines", [])):
            timing = f"（{windows[j][0]:g}至{windows[j][1]:g}秒）" if j < len(windows) else ""
            if v.startswith("【旁白"):
                lines.append(f"  后期旁白预留{timing}：此处仅按画面动作演绎，不生成解说，不让人物代念旁白。")
            else:
                lines.append(f"  角色演绎台词{timing}：{v.strip()}")
    return NL.join(lines)


def _scene_section(group):
    """第 5 段：按出现顺序列出各场景七要素，去重，同场景逐字一致。"""
    seen, blocks = set(), []
    for shot in group["shots"]:
        name = shot["scene_name"]
        if name not in seen:
            seen.add(name)
            blocks.append(shot["scene_desc"].strip())
    return NL.join(blocks)


def _audio_section(audio, voice_ref_line=VOICE_REF_LINE_DEFAULT):
    rule = VOICE_REF_LINE_DEFAULT
    if audio.get("mode") == "silent":
        return "音频：不要任何声音。" + rule + "\n不要字幕。"
    lines = ["音频：", rule,
             "只生成分镜中明确列出的角色对白、独白或演唱，保留角色表演和口型；未列出台词时不生成任何人声。",
             f"环境音——{audio.get('ambient','按场景自然生成')}。",
             f"动作音——{audio.get('action','与动作对应')}。"]
    if audio.get('mode') == 'nobgm':
        lines.append('无BGM，保留角色台词、环境音和动作音。')
    else:
        lines.append(f"BGM——{audio.get('bgm','无')}。如有音乐则仅为低音量纯音乐，无人声无歌词。")
    return NL.join(lines + ['不要字幕。'])


def assemble_prompt(group, binding, overview, warnings, style_block,
                    env_activity, audio, ratio="16:9",
                    voice_ref_line=VOICE_REF_LINE_DEFAULT):
    """组装一条完整的九段式提示词。

    参数
    ----
    group         : shot_grouper.group_shots 的单个组输出
    binding       : 素材绑定声明正文（人物/场景/道具，不含"素材绑定："前缀）
    overview      : 一句话概述正文
    warnings      : list[str] 全局警告（空间布局/对白或无对白/镜头数）
    style_block   : 已选预设的完整原文；传None时按镜头style_selection直接读取
    env_activity  : 环境活动正文
    audio         : dict，见 _audio_section
    ratio         : 画幅比例，结尾段使用
    voice_ref_line: 保留的兼容参数；音频规则固定为禁止生成旁白
    """
    preset_id, canonical = group_style(group)
    if style_block is None:
        style_block = canonical
    preflight = validate_group(group, style_block)
    failures = [x["message"] for x in preflight if x["level"] == "error"]
    if failures:
        raise ValueError("; ".join(failures))
    sections = [
        # 1 素材绑定声明
        f"素材绑定：{binding.strip()}",
        # 2 一句话概述
        overview.strip(),
        # 3 全局警告
        NL.join(_warn_line(w) for w in warnings),
        # 4 分镜段落（逐镜头角色台词及旁白预留窗口）
        _storyboard(group),
        # 5 场景完整描述
        _scene_section(group),
        # 6 风格块
        wrap_block(preset_id),
        # 7 环境活动
        f"环境活动：{env_activity.strip()}",
        # 8 音频段（仅角色人声）
        _audio_section(audio, voice_ref_line),
        # 9 结尾
        f"{group['integer_seconds']}秒。{ratio}。",
    ]
    if audio.get("mode") == "silent" and any(v.startswith("【角色开口") for s in group["shots"] for v in s.get("voice_lines", [])):
        raise ValueError("静音模式不得配置角色台词")
    prompt = NL.join(sections)
    issues = validate_group(group, style_block, assembled_text=prompt)
    errors = [i["message"] for i in issues if i["level"] == "error"]
    if errors:
        raise ValueError("; ".join(errors))
    return prompt


def build_all(packed, **common):
    """对分组列表批量组装，返回 [(group_id, integer_seconds, prompt)]。"""
    out = []
    for group in packed:
        out.append((group["group_id"], group["integer_seconds"],
                    assemble_prompt(group, **common)))
    return out


# ===========================================================================
# 生成前参数规则：检查脚本结构和提示词字段。
#   1. 仅使用用户预设原文；真人优先，动画需物理真实性降级依据；
#   2. 参照所选M秒上限的完整场景组，内部镜头数量按教学需要确定；
#   3. 人声行必须标注归属：旁白含【旁白…不开口】、台词含【角色开口】；
#   4. 用户预设原文不改写；新编动作描述仍检查眼部光效；
#   5. 一句旁白/台词对应一个画面，多句必须逐句绑定时间窗（2026-11-05）。
# ===========================================================================

# 内部镜头时间戳：形如 0-4s / 4–9s（仅匹配带 s 的时间戳，避免误判 85mm、F1.4）
_TS_RE = re.compile(r"(?<!\d)(\d{1,2})\s*[-–]\s*(\d{1,2})\s*s")
_FILM_RE = re.compile(r"参考[^。\n]*《[^》]+》")
# 眼部光效描写（2026-11-05 用户纠正）：不靠“禁止”否定句，而是提示词里根本不写。
# 同一句中只要同时出现“眼部词”和“光效字”，无论肯定/否定都拦截——否定句也会把
# “眼睛+光”喂给模型，实测仍会生成发光效果。
_EYE_TERM_RE = re.compile(r"(眼睛|眼神|瞳孔|双眼|目光|眼眸|眼波|眼底|眼中|眼里|眼内|眼角)")
_EYE_GLOW_RE = re.compile(r"[光亮映闪辉炬电耀莹晶]")
_SENT_SPLIT_RE = re.compile(r"[。！？!?\n；;]")


def find_eye_glow(text):
    """返回文本中所有“眼部词 + 光效字”同句的违规片段（肯定/否定都不允许）。

    覆盖：眼睛里映着晨光、眼中有光、眼睛发亮/一亮、目光如炬/如电、目光闪烁、
    眼神明亮、眼角余光、瞳孔反光等。安全描写（眼神坚毅/复杂、目光平视、眼神
    变化）因不含光效字而放行。
    """
    hits = []
    for sent in _SENT_SPLIT_RE.split(str(text)):
        # “目光/眼光”本身的“光”字是词的一部分、不算光效，先剔除再检测
        check = sent.replace("目光", "目＿").replace("眼光", "眼＿")
        if _EYE_TERM_RE.search(sent) and _EYE_GLOW_RE.search(check):
            hits.append(sent.strip())
    return hits


def count_internal_shots(shot):
    """统计单个分镜 block 内的内部镜头数（按内部时间戳计数）。

    block 未显式写内部时间戳时，该分镜本身按 1 个镜头计。
    """
    block = str(shot.get("block", ""))
    return max(1, len(_TS_RE.findall(block)))


def _sentence_count(line):
    # Strip ownership/actor prefixes; decimals such as 3.14 do not split sentences.
    text = line.split("——", 1)[-1]
    text = re.sub(r"^【[^】]*】", "", text).strip('“”\" \n')
    parts = re.split(r"[。！？!?]+|(?<!\d)\.(?!\d)(?:\s+|$)", text)
    return len([p for p in parts if p.strip('“”\" \n')])


def validate_motion(shot, start, end, timestamps):
    """检查节奏与动作计划结构；动作描述须对应教学内容。"""
    errors = []
    reason = str(shot.get("teaching_hold_reason", "")).strip()
    if not reason:
        spans = timestamps or [(start, end)]
        if any(not 3 <= b-a <= 4 for a, b in spans):
            errors.append("普通叙事每个分镜必须为3–4秒；请无损调整分镜，不能用静态尾帧补时。")
        return errors
    if reason in {"便于观察", "方便观察", "教学需要", "保持同一机位便于比较"}:
        errors.append("教学长镜头须说明具体观察对象、变化及为何不能切镜，不能只写便于观察。")
    motion = shot.get("motion_plan")
    if not isinstance(motion, dict):
        return errors + ["教学长镜头必须提供motion_plan：camera、fixed_objects、beats。"]
    for key in ("camera", "fixed_objects"):
        if not isinstance(motion.get(key), str) or not motion[key].strip():
            errors.append("motion_plan必须分别说明摄像机运动和位置固定的对象；没有固定对象时填写‘无’。")
    beats = motion.get("beats")
    if not isinstance(beats, list) or not beats:
        return errors + ["教学长镜头必须逐时间段写明可见变化，覆盖完整镜头。"]
    cursor = start
    for beat in beats:
        if not isinstance(beat, dict):
            errors.append("动作进程条目必须为对象。")
            break
        a, b = beat.get("start"), beat.get("end")
        if (isinstance(a, bool) or isinstance(b, bool)
                or not isinstance(a, (int, float)) or not isinstance(b, (int, float))
                or not math.isfinite(a) or not math.isfinite(b)
                or abs(a-cursor) > 1e-6 or not 0 < b-a <= 4 or b > end):
            errors.append("动作进程使用组内秒数，每段不超过4秒，连续无空档覆盖整个教学长镜头；这些不是切镜。")
            break
        change = beat.get("visible_change")
        if not isinstance(change, str) or not change.strip() or change.strip('。 ') in {
            "便于观察", "继续观察", "保持不变", "画面静止", "整个画面静止", "无变化"}:
            errors.append("动作进程必须说明具体可见变化，不能用观察或静止代替。")
        cursor = b
    if abs(cursor-end) > 1e-6:
        errors.append("动作进程未覆盖教学长镜头结尾。")
    return errors


def validate_group(group, style_block, min_internal_shots=6,
                   full_scene_seconds=15, subject=None, assembled_text=None, allow_live_action=False):
    """硬检查内容/时间/人声归属；普通分镜3–4秒，教学长镜头须有完整动作计划。
    教学长镜头可包含多句，但必须逐句分行并给 voice_windows 与 teaching_hold_reason。
    """
    errors, warnings = [], []
    shots = group.get("shots", [])
    seconds = group.get("integer_seconds", 0)
    cap = group.get("max_seconds", 15)
    model = group.get("model", "seedance_2.0_fast")
    if LIMITS.get(model) != cap:
        errors.append("组内模型与时长上限不一致")
    bounds = group.get("boundaries", [])
    if not isinstance(seconds, int) or isinstance(seconds, bool) or not 5 <= seconds <= cap:
        errors.append(f"生成组时长须为 5–{cap} 整数秒。")
    if (len(bounds) != len(shots) + 1 or not bounds or bounds[0] != 0
            or bounds[-1] != seconds or any(not isinstance(b, int) for b in bounds)
            or any(b <= a for a, b in zip(bounds, bounds[1:]))):
        errors.append("镜头边界必须严格递增、覆盖完整生成组，且为整数秒。")
    sb = str(style_block)
    try:
        preset_id, canonical = group_style(group)
        if sb != canonical:
            errors.append("风格块必须使用已选用户预设原文，不允许自由编写或混搭。")
        if assembled_text is not None:
            validate_prompt_style(assembled_text, preset_id)
    except ValueError as error:
        errors.append(str(error))
    for i, shot in enumerate(shots):
        block = str(shot.get("block", ""))
        # 内部时间戳使用生成组坐标；若出现，必须完整覆盖该 shot。
        timestamps = [(int(a), int(b)) for a, b in _TS_RE.findall(block)]
        if timestamps and len(bounds) == len(shots) + 1:
            if (timestamps[0][0] != bounds[i] or timestamps[-1][1] != bounds[i+1]
                    or any(b <= a for a, b in timestamps)
                    or any(a[1] != b[0] for a, b in zip(timestamps, timestamps[1:]))):
                errors.append(f"镜头 {i} 内部时间戳必须连续覆盖自身组内时间窗。")
        if len(bounds) == len(shots) + 1:
            errors.extend(validate_motion(shot, bounds[i], bounds[i+1], timestamps))
        voices = [str(x) for x in shot.get("voice_lines", [])]
        for line in voices:
            if not (line.startswith("【旁白") or line.startswith("【角色开口")):
                errors.append("人声必须标注旁白或角色开口归属：" + line)
            if line.startswith("【旁白"):
                label = line.split("】", 1)[0]
                if "画外音" not in label or "不开口" not in label:
                    errors.append("旁白标注必须同时包含画外音、人物不开口：" + line)
            if _sentence_count(line) != 1:
                errors.append("每条人声须为一个完整语义句；多句先拆行并绑定画面：" + line)
        if len(voices) > 1:
            windows = shot.get("voice_windows", [])
            if not shot.get("teaching_hold_reason") or len(windows) != len(voices):
                errors.append("一镜多句需教学长镜头理由及逐句 voice_windows，否则拆镜。")
            elif len(bounds) == len(shots) + 1:
                previous = bounds[i]
                for w in windows:
                    if not isinstance(w, (list, tuple)) or len(w) != 2 or not previous <= w[0] < w[1] <= bounds[i+1]:
                        errors.append("逐句时间窗必须有序、不重叠且在镜头范围内。")
                        break
                    previous = w[1]
    full_text = assembled_text if assembled_text is not None else "\n".join(
        [sb] + [str(s.get(k, "")) for s in shots for k in ("block", "scene_desc")])
    for sentence in re.split(r"[。！？!?\n；;]", full_text):
        if "保持不变" in sentence and not re.search(r"(?:位置|机位|焦距|构图|身份|服装|颜色|比例|尺寸|数量|形状|朝向|光线|音色).{0,8}保持不变", sentence):
            errors.append("避免笼统的‘保持不变’；请明确限定摄像机或具体对象的属性，并另写可见变化。")
        if re.search(r"(?:整个|全幅|全程)画面(?:保持)?静止|画面(?:完全)?定格|冻结时间", sentence):
            errors.append("不能要求整幅画面静止、定格或冻结时间；固定机位须与主体动作分开描述。")
    # User-supplied blocks contain natural eye highlights. Preserve them verbatim;
    # retain the existing guard only for newly authored scene/action descriptions.
    eye_text = full_text
    try:
        preset_id, canonical = group_style(group)
        if assembled_text is not None:
            eye_text = validate_prompt_style(full_text, preset_id)
        elif sb == canonical:
            eye_text = full_text.replace(canonical, '', 1)
    except ValueError:
        pass
    for bad in find_eye_glow(eye_text):
        errors.append("眼部光效描写应改用视线/肌肉/睁闭表达：" + bad)
    return ([{"level": "error", "message": x} for x in errors]
            + [{"level": "warning", "message": x} for x in warnings])
