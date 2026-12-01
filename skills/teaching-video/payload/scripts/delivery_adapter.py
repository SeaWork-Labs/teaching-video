# -*- coding: utf-8 -*-
"""delivery v1.2（text_only，兼容 v1.1）→ 下游消费结构适配层。

定位：点⓪「语文/数学课程视频脚本 Skill」产出的单课交付包（delivery.json）是
流水线内部中间产物，不对外交付。本模块把下游所需字段映射为点①–⑥可直接消费的结构：
v1.2 保留 v1.1 全部镜头/声音/证据字段，新增必填 subject 与数学 math_design，
现有映射逻辑对两个版本均适用。

  - flatten_shots      逐镜头拍平 + 镜头内相对秒数 → 全局时间戳
  - asset_registry     角色/场景/道具按 ID 索引
  - build_asset_plan   点②：需生图资产候选（角色/场景/重要道具）
  - build_voice_script 人声清单（供旁白独立生成及角色台词视频提示词）
  - build_voice_by_shot 点④：按镜头返回已格式化人声行（voice_lines）
  - build_late_overlays 点⑥后期：delivery.overlays 转后期叠加（不进生成画面）
  - build_english_captions 英语学科：重点单词标签（key_word overlay，非整句字幕）
  - build_grouper_input 点④：贪心分组所需镜头（含 voice_lines）
  - build_scene_segments 点⑥：分组+单元文件 → 场景片段（含组内跨场景拆分，供异场景叠化）

口径：
  - 一节课 1–2 个视频，每个视频是独立成片，时间轴在 video 内从 0 累计，不跨
    video 累加。
  - shot 的 audio/sound_cues/actions/overlays 原生 start/end 为「镜头内相对值」，
    本模块统一加上该镜头全局起点，得到全局时间。
  - 画面零文字铁律：delivery.overlays 不交给视频模型在画面内绘字，一律转成
    点⑥后期叠加项（build_late_overlays），与字幕同属后期合成。
"""
import json


# 支持的 delivery schema：v1.2 为当前点⓪规则，v1.1 向后兼容（字段为 v1.2 子集）
SUPPORTED_SCHEMA_VERSIONS = ("1.2", "1.1")


def load_delivery(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if str(data.get("schema_version")) not in SUPPORTED_SCHEMA_VERSIONS:
        raise ValueError(
            f"仅支持 delivery schema {'/'.join(SUPPORTED_SCHEMA_VERSIONS)}，"
            f"收到 {data.get('schema_version')}")
    if data.get("status") != "ready":
        raise ValueError(f"delivery 未就绪（status={data.get('status')}），下游不消费 blocked 包")
    return data


def asset_registry(delivery):
    assets = delivery["assets"]
    return {
        "characters": {x["id"]: x for x in assets["characters"]},
        "scenes": {x["id"]: x for x in assets["scenes"]},
        "props": {x["id"]: x for x in assets["props"]},
    }


def _shift(elements, shot_start):
    """把元素镜头内 start/end 平移为全局时间，返回副本列表。"""
    out = []
    for el in elements:
        e = dict(el)
        e["global_start"] = round(shot_start + float(el["start"]), 3)
        e["global_end"] = round(shot_start + float(el["end"]), 3)
        out.append(e)
    return out


def flatten_shots(delivery):
    """每个 video 的 shots 拍平并计算全局时间；返回 {video_id: [shot, ...]}。"""
    result = {}
    for video in delivery["videos"]:
        vid = video["id"]
        shots, cursor = [], 0.0
        for shot in video["shots"]:
            dur = float(shot["duration_seconds"])
            g_start, g_end = round(cursor, 3), round(cursor + dur, 3)
            shots.append({
                "video_id": vid,
                "shot_id": shot["id"],
                "segment_id": shot["segment_id"],
                "global_start": g_start,
                "global_end": g_end,
                "duration_seconds": dur,
                "timing_status": shot["timing_status"],
                "teaching_hold_reason": shot.get("teaching_hold_reason", ""),
                "visual": shot["visual"],
                "camera": shot["camera"],
                "atmosphere": shot["atmosphere"],
                "character_ids": shot["character_ids"],
                "scene_id": shot["scene_id"],
                "prop_ids": shot["prop_ids"],
                "claim_ids": shot["claim_ids"],
                "audio": _shift(shot["audio"], cursor),
                "sound_cues": _shift(shot["sound_cues"], cursor),
                "actions": _shift(shot["actions"], cursor),
                "overlays": _shift(shot["overlays"], cursor),
                "transition": shot["transition"],
                "acceptance": shot["acceptance"],
            })
            cursor += dur
        result[vid] = shots
    return result


def build_asset_plan(delivery):
    """点②候选清单：角色/场景全部需生图；道具附引用计数，由点②按规则定 need_image。"""
    reg = asset_registry(delivery)
    flat = flatten_shots(delivery)
    prop_refs = {}
    for shots in flat.values():
        for s in shots:
            for pid in s["prop_ids"]:
                prop_refs[pid] = prop_refs.get(pid, 0) + 1

    items = []
    for cid, c in reg["characters"].items():
        items.append({"category": "character", "id": cid, "name": c["name"],
                      "need_image": True, "ref_count": 1})
    for sid, sc in reg["scenes"].items():
        items.append({"category": "scene", "id": sid, "name": sc["id"],
                      "need_image": True, "ref_count": 1})
    for pid, p in reg["props"].items():
        items.append({"category": "prop", "id": pid, "name": p["id"],
                      "need_image": None, "ref_count": prop_refs.get(pid, 0)})
    return {"items": items}


def build_voice_script(delivery):
    """人声原文及位置清单。narration送独立旁白工具，其余通道随视频生成。"""
    voices = []
    for shots in flatten_shots(delivery).values():
        for s in shots:
            for a in s["audio"]:
                voices.append({
                    "video_id": s["video_id"], "shot_id": s["shot_id"],
                    "channel": a["channel"], "speaker_id": a["speaker_id"],
                    "addressee_ids": a["addressee_ids"], "text": a["text"],
                    "performance": a["performance"],
                    "global_start": a["global_start"], "global_end": a["global_end"],
                })
    voices.sort(key=lambda x: (x["video_id"], x["global_start"]))
    return voices


# 人声通道 → 中文标签
_CHANNEL_LABELS = {
    "narration": "旁白",
    "dialogue": "对白",
    "monologue": "独白",
    "singing": "演唱",
}


def _format_voice_line(audio, char_names):
    """把一条人声格式化为提示词 voice_lines 字符串，并显式标注归属。

    规则（2026-11-04）：
      - 旁白是画外音，人物嘴唇不动、不开口，统一使用上传音色；
      - 对白/独白/演唱是角色开口，标注角色名；
      - 两者同段出现时各自标注，不得混淆。
    """
    text = str(audio["text"]).strip()
    if audio["channel"] == "narration":
        return f"【旁白·画外音，人物不开口】旁白——“{text}”"
    name = char_names.get(audio["speaker_id"], audio["speaker_id"])
    label = _CHANNEL_LABELS.get(audio["channel"], audio["channel"])
    return f"【角色开口·{label}】{name} {label}——“{text}”"


def build_voice_by_shot(delivery):
    """按镜头返回已格式化的人声行（供 prompt_builder 的 shot.voice_lines）。

    返回 {video_id: {shot_id: [voice_line, ...]}}，顺序与镜头/音频一致。
    """
    reg = asset_registry(delivery)
    char_names = {cid: c.get("name", cid) for cid, c in reg["characters"].items()}
    out = {}
    for vid, shots in flatten_shots(delivery).items():
        shot_map = {}
        for s in shots:
            shot_map[s["shot_id"]] = [
                _format_voice_line(a, char_names) for a in sorted(s["audio"], key=lambda a: a["start"])
            ]
        out[vid] = shot_map
    return out


def build_late_overlays(delivery):
    """点⑥后期叠加：delivery.overlays 转后期项（不进生成画面），按全局时间排列。"""
    late = []
    for shots in flatten_shots(delivery).values():
        for s in shots:
            for o in s["overlays"]:
                late.append({
                    "video_id": s["video_id"], "shot_id": s["shot_id"],
                    "id": o["id"], "anchor": o.get("anchor", {}),
                    "text": o["text"], "purpose": o["purpose"],
                    "global_start": o["global_start"], "global_end": o["global_end"],
                })
    late.sort(key=lambda x: (x["video_id"], x["global_start"]))
    return late


# 历史学科分类常量（兼容保留）；不决定画风，所有学科均真人优先
STEM_SUBJECTS = ("physics", "chemistry", "biology", "science")


# 重点单词 overlay 的 purpose 标记：点0 用 overlay 承载英语重点单词标签
KEY_WORD_PURPOSE = "key_word"


def build_english_captions(delivery):
    """英语学科重点单词标签：本课核心教学单词的视觉标签（**不是整句旁白字幕**）。

    2026-11-05 口径变更：从“每条人声一条整句贴片”改为“重点单词标签”。
    点0 在 delivery.overlays 中以 purpose="key_word" 列出本课重点单词（全片
    数量按教学目标决定，每个绑定对应镜头/场景与时间窗）；本函数筛选这些
    overlay 产出单词标签，点⑥以大字号圆角标签样式烧录，禁止整句字幕。
    非英语学科返回空列表；英语学科但无 key_word overlay 时也返回空列表。
    """
    if str(delivery.get("subject")) != "english":
        return []
    labels = []
    for shots in flatten_shots(delivery).values():
        for s in shots:
            for o in s["overlays"]:
                if o.get("purpose") != KEY_WORD_PURPOSE:
                    continue
                labels.append({
                    "video_id": s["video_id"], "shot_id": s["shot_id"],
                    "scene_id": s["scene_id"],
                    "text": str(o["text"]).strip(),
                    "purpose": KEY_WORD_PURPOSE,
                    "global_start": o["global_start"],
                    "global_end": o["global_end"],
                })
    labels.sort(key=lambda x: (x["video_id"], x["global_start"]))
    return labels


def build_grouper_input(delivery):
    """点④输入：每个 video 给出 shot_grouper 可消费的镜头（key/duration/scene_name）。

    block/scene_desc 由点④ LLM 依据 visual/camera/atmosphere 与场景七要素生成。
    """
    reg = asset_registry(delivery)
    voice_by_shot = build_voice_by_shot(delivery)
    out = {}
    for vid, shots in flatten_shots(delivery).items():
        rows = []
        for s in shots:
            scene = reg["scenes"].get(s["scene_id"], {})
            rows.append({
                "key": s["shot_id"],
                "duration": s["duration_seconds"],
                "scene_name": s["scene_id"],
                "visual": s["visual"],
                "camera": s["camera"],
                "atmosphere": s["atmosphere"],
                "scene_hint": scene.get("description", ""),
                # 该镜头人声行（旁白/台词），点④写入九段式提示词
                "voice_lines": voice_by_shot[vid].get(s["shot_id"], []),
                "audio": sorted(s["audio"], key=lambda a: a["start"]),
                "teaching_hold_reason": s["teaching_hold_reason"],
            })
        out[vid] = rows
    return out


def build_scene_segments(groups, observed_units):
    """按生成文件实长映射脚本镜头时轴。"""
    from timeline import observed_segments
    return observed_segments(groups, observed_units)


# ---------------------------------------------------------------------------
# 自测：构造最小 delivery（1 视频 2 镜头，含人声/音效/贴片），验证时间平移与映射
# ---------------------------------------------------------------------------

def prepare_group_fields(group):
    """group_shots 后调用：自动把原稿人声时序映射到组内秒数，保留实际读法。
    block/scene_desc 仍由导演阶段填写；不会把这些规划时间当作实际 ASR。
    """
    expected = []
    for i, shot in enumerate(group["shots"]):
        a, b = group["boundaries"][i:i+2]
        scale = (b-a)/float(shot["duration"])
        audio = sorted(shot.get("audio", []), key=lambda x: x["start"])
        if len(audio) != len(shot.get("voice_lines", [])):
            raise ValueError("镜头人声原始条目与格式化人声数量不符")
        shot["voice_windows"] = [[a+x["start"]*scale,a+x["end"]*scale] for x in audio]
        for x in audio:
            expected.append({k:x[k] for k in ("id","text","spoken_text") if k in x})
    group["expected_voice"] = expected
    return group
