"""Optional standard-library checks. Content truth and visual quality require AI review."""
import argparse
import csv
import hashlib
import io
import json
import math
import pathlib
import re
import sys

SKILL = pathlib.Path(__file__).resolve().parents[1]


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def schema_errors(value, spec, root, at="$"):
    errors = []
    if "$ref" in spec:
        spec = root["$defs"][spec["$ref"].split("/")[-1]]
    if "const" in spec and value != spec["const"]:
        errors.append(f"{at}: wrong constant")
    if "enum" in spec and value not in spec["enum"]:
        errors.append(f"{at}: invalid enum")
    kind = spec.get("type")
    matches = {
        "object": isinstance(value, dict), "array": isinstance(value, list),
        "string": isinstance(value, str), "boolean": isinstance(value, bool),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
    }
    if kind and not matches[kind]:
        return errors + [f"{at}: expected {kind}"]
    if kind == "object":
        props = spec.get("properties", {})
        for key in spec.get("required", []):
            if key not in value:
                errors.append(f"{at}.{key}: missing")
        for key, item in value.items():
            if key in props:
                errors += schema_errors(item, props[key], root, f"{at}.{key}")
            elif spec.get("additionalProperties") is False:
                errors.append(f"{at}.{key}: unknown field")
    elif kind == "array":
        if len(value) < spec.get("minItems", 0):
            errors.append(f"{at}: too few items")
        for i, item in enumerate(value):
            errors += schema_errors(item, spec.get("items", {}), root, f"{at}[{i}]")
    elif kind == "string":
        if len(value) < spec.get("minLength", 0):
            errors.append(f"{at}: empty string")
        if "pattern" in spec and not re.search(spec["pattern"], value):
            errors.append(f"{at}: pattern mismatch")
    elif kind in ("integer", "number"):
        if not math.isfinite(value):
            errors.append(f"{at}: non-finite number")
        if value < spec.get("minimum", -math.inf) or value > spec.get("maximum", math.inf):
            errors.append(f"{at}: outside number range")
        if "exclusiveMinimum" in spec and value <= spec["exclusiveMinimum"]:
            errors.append(f"{at}: outside number range")
    return errors


def safe_path(root, relative):
    if "\\" in relative or not relative or "://" in relative:
        raise ValueError("path must be a portable relative path")
    p = pathlib.PurePosixPath(relative)
    if p.is_absolute() or ".." in p.parts or re.match(r"^[A-Za-z]:", relative):
        raise ValueError("path escapes package root")
    target = (root / relative).resolve()
    if target != root.resolve() and root.resolve() not in target.parents:
        raise ValueError("path escapes package root")
    return target


def file_errors(root, files):
    errors = []
    seen = set()
    for entry in files:
        rel = entry["path"]
        if rel in seen:
            errors.append(f"files: duplicate path {rel}")
        seen.add(rel)
        try:
            target = safe_path(root, rel)
            data = target.read_bytes()
            if len(data) != entry["bytes"]:
                errors.append(f"{rel}: byte count mismatch")
            if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                errors.append(f"{rel}: sha256 mismatch")
        except (ValueError, OSError) as error:
            errors.append(f"{rel}: {type(error).__name__}")
    return errors


def validate(delivery_path):
    data = load(delivery_path)
    schema = load(SKILL / "assets/templates/delivery.schema.json")
    errors = schema_errors(data, schema, schema)
    if errors:
        return errors
    root = delivery_path.parent
    errors += file_errors(root, data["files"])
    file_map = {x["path"]: x for x in data["files"]}
    ready = data["status"] == "ready"
    if ready and (not data["videos"] or not data["sources"] or not data["claims"]):
        errors.append("ready: expected videos and evidence")
    if ready and data["subject"] == "chinese" and not 1 <= len(data["videos"]) <= 2:
        errors.append("chinese: expected 1-2 videos")
    if ready and (data["failures"] or not data["audit"]["contract_checked"]
                  or not data["audit"]["ai_content_reviewed"] or data["audit"]["rounds"] < 1):
        errors.append("ready: incomplete gates")
    if ready and not data["audit"]["checks"]:
        errors.append("audit: missing check evidence")
    if ready and any(x["result"] == "fail" for x in data["audit"]["checks"]):
        errors.append("audit: failed check")
    if ready and any(x["severity"] in ("blocking", "major") and x["status"] != "resolved"
                     for x in data["audit"]["issues"]):
        errors.append("audit: unresolved blocking/major issue")
    if not ready and not data["failures"]:
        errors.append("blocked: missing recovery requirements")
    if ready and any(not data["course"].get(k) for k in ("text", "teaching_goals")):
        errors.append("course: missing essential ready content")
    if ready and data["subject"] == "chinese" and not data["course"].get("author"):
        errors.append("course.author: Chinese text requires verified author attribution")
    for key, locked in data["course"]["locked_fields"].items():
        if data["course"].get(key) != locked:
            errors.append(f"course.{key}: locked field changed")
    ids = set()

    def index(items, name):
        result = {}
        for item in items:
            if item["id"] in ids:
                errors.append(f"{name}/{item['id']}: duplicate ID")
            ids.add(item["id"])
            result[item["id"]] = item
        return result

    sources = index(data["sources"], "sources")
    claims = index(data["claims"], "claims")
    characters = index(data["assets"]["characters"], "characters")
    scenes = index(data["assets"]["scenes"], "scenes")
    props = index(data["assets"]["props"], "props")
    index(data["videos"], "videos")
    rules = {x["id"] for x in load(SKILL / "assets/history/rules.json")["records"]}

    def references(item, where):
        for key, targets in (("claim_ids", claims), ("source_ids", sources),
                             ("character_ids", characters), ("prop_ids", props), ("rule_ids", rules)):
            for value in item.get(key, []):
                if value not in targets:
                    errors.append(f"{where}.{key}: unresolved {value}")
        for path in item.get("reference_files", []):
            if path not in file_map or file_map[path]["kind"] != "reference_text":
                errors.append(f"{where}.reference_files: unpackaged reference {path}")

    for source in sources.values():
        path = source["snapshot_path"]
        if path not in file_map or file_map[path]["kind"] not in ("evidence", "reference_text"):
            errors.append(f"{source['id']}: unpackaged evidence")
        else:
            try:
                if source["excerpt"] not in safe_path(root, path).read_text(encoding="utf-8"):
                    errors.append(f"{source['id']}: excerpt missing from snapshot")
            except (OSError, UnicodeError, ValueError):
                errors.append(f"{source['id']}: unreadable text snapshot")
    for claim in claims.values():
        references(claim, claim["id"])
        if claim["kind"] in ("historical", "textual", "interpretation", "mathematical_fact", "scientific_fact", "scientific_derivation", "linguistic_fact") and not claim["source_ids"]:
            errors.append(f"{claim['id']}: no supporting source")
    for item in [*characters.values(), *scenes.values(), *props.values()]:
        references(item, item["id"])
        if ready and not item["claim_ids"]:
            errors.append(f"{item['id']}: no design/evidence classification")

    clarifications = index(data["decisions"]["clarifications"], "clarifications")
    resolutions = data["decisions"]["input_resolutions"]
    resolved_fields = set()
    for resolution in resolutions:
        field = resolution["field"]
        if field in resolved_fields:
            errors.append(f"input_resolutions.{field}: duplicate decision")
        resolved_fields.add(field)
        references(resolution, f"input_resolutions.{field}")
        if resolution["origin"] in ("bundled", "public_research") and not resolution.get("source_ids"):
            errors.append(f"input_resolutions.{field}: research requires sources")
        if resolution["origin"] == "ai_default" and field in (
                "subject", "audience", "grade", "teaching_goals", "content_scope", "learning_stage"):
            errors.append(f"input_resolutions.{field}: teaching decision cannot be an unresearched default")
        clarification_id = resolution.get("clarification_id")
        if clarification_id:
            clarification = clarifications.get(clarification_id)
            if not clarification or field not in clarification["fields"]:
                errors.append(f"input_resolutions.{field}: invalid clarification reference")
            if resolution["origin"] in ("ai_design", "ai_default") and not resolution.get("source_ids"):
                errors.append(f"input_resolutions.{field}: fallback requires research evidence")
    for clarification in clarifications.values():
        if clarification["outcome"] != "delegated" and not clarification["question"].strip():
            errors.append(f"{clarification['id']}: missing actual question")
        if clarification["outcome"] != "no_answer" and not clarification["reply"].strip():
            errors.append(f"{clarification['id']}: missing actual reply")
        if ready:
            linked = {r["field"] for r in resolutions if r.get("clarification_id") == clarification["id"]}
            if not set(clarification["fields"]).issubset(linked):
                errors.append(f"{clarification['id']}: unresolved clarification fields")

    types = [x["type"] for x in data["videos"]]
    if data["subject"] == "chinese" and len(types) != len(set(types)):
        errors.append("videos: duplicate type")
    if "biography" in types and "background" in types and not data["decisions"]["exceptions"]:
        errors.append("videos: biography/background need explicit exception")
    placements = {"biography": "early_author_intro", "background": "early_background_intro",
                  "content": "before_text_instruction", "math_intro": "lesson_opening",
                  "math_explanation": "concept_instruction", "math_problem": "problem_solving",
                  "math_review": "review_transfer", "lesson_intro": "lesson_opening",
                  "lesson_explanation": "concept_instruction", "lesson_problem": "problem_solving",
                  "lesson_review": "review_transfer"}
    stages = {"math_intro": "introduction", "math_explanation": "explanation",
              "math_problem": "problem_solving", "math_review": "review"}
    for video in data["videos"]:
        is_math = video["type"] in stages
        is_general = video["type"].startswith("lesson_")
        general_subjects = {"english", "physics", "chemistry", "biology", "science", "geography"}
        if is_math != (data["subject"] == "math") or is_general != (data["subject"] in general_subjects):
            errors.append(f"{video['id']}: subject/type mismatch")
        if is_math and "math_design" not in video:
            errors.append(f"{video['id']}: missing math_design")
        if not is_math and "math_design" in video:
            errors.append(f"{video['id']}: math_design on non-math video")
        if video["placement"] != placements[video["type"]]:
            errors.append(f"{video['id']}: incorrect placement")
        if video["type"] == "content":
            if video["content_scope"] == "not_applicable" or not video["text_selection"]:
                errors.append(f"{video['id']}: missing content selection")
            word_count = len(re.sub(r"[\s，。！？；：、“”‘’《》…—]", "", data["course"]["text"]))
            if video["content_scope"] == "full_text" and word_count > 60:
                errors.append(f"{video['id']}: long text requires excerpt preview")
        elif (is_math or is_general) and video["content_scope"] != "knowledge_scenario":
            errors.append(f"{video['id']}: math requires knowledge_scenario")
        elif not is_math and not is_general and video["content_scope"] != "not_applicable":
            errors.append(f"{video['id']}: content scope doesn't match type")
        planned = sum(x["duration_seconds"] for x in video["shots"])
        duration_spec = video["duration_spec"]
        if duration_spec["min_seconds"] > duration_spec["max_seconds"]:
            errors.append(f"{video['id']}: duration_spec min exceeds max")
        if not duration_spec["min_seconds"] <= duration_spec["planning_target_seconds"] <= duration_spec["max_seconds"]:
            errors.append(f"{video['id']}: duration_spec planning target outside range")
        if abs(video["target_duration_seconds"] - duration_spec["planning_target_seconds"]) > 0.001:
            errors.append(f"{video['id']}: target duration differs from planning target")
        if duration_spec["mode"] == "exact" and abs(duration_spec["min_seconds"] - duration_spec["max_seconds"]) > 0.001:
            errors.append(f"{video['id']}: exact duration requires equal bounds")
        if duration_spec["origin"] == "agent" and duration_spec["mode"] != "agent_design":
            errors.append(f"{video['id']}: agent duration requires agent_design mode")
        if duration_spec["origin"] == "user" and duration_spec["mode"] == "agent_design":
            errors.append(f"{video['id']}: user duration cannot use agent_design mode")

        plan = video["capacity_plan"]
        segments = index(video["segments"], video["id"] + "/segments")
        plan_segment_ids = {item["segment_id"] for item in plan["must_cover"]}
        for item in plan["must_cover"]:
            if item["segment_id"] not in segments:
                errors.append(f"{video['id']}/capacity_plan.must_cover: unresolved segment {item['segment_id']}")
        budget_ids = [item["segment_id"] for item in plan["time_budget"]]
        if len(budget_ids) != len(set(budget_ids)):
            errors.append(f"{video['id']}/capacity_plan.time_budget: duplicate segment")
        if set(budget_ids) != set(segments):
            errors.append(f"{video['id']}/capacity_plan.time_budget: must cover every segment exactly once")
        if not plan_segment_ids.issubset(set(segments)):
            errors.append(f"{video['id']}/capacity_plan.must_cover: unresolved segment")
        planned_by_segment = {}
        for shot in video["shots"]:
            planned_by_segment[shot["segment_id"]] = planned_by_segment.get(shot["segment_id"], 0) + shot["duration_seconds"]
        budget_total = 0
        for item in plan["time_budget"]:
            budget_total += item["seconds"]
            component_total = item["speech_seconds"] + item["observation_seconds"] + item["action_pause_seconds"]
            if component_total > item["seconds"] + 0.001:
                errors.append(f"{video['id']}/capacity_plan.time_budget/{item['segment_id']}: components exceed budget")
            actual = planned_by_segment.get(item["segment_id"])
            if actual is not None and abs(actual - item["seconds"]) > 0.5:
                errors.append(f"{video['id']}/capacity_plan.time_budget/{item['segment_id']}: budget differs from shot duration")
        if abs(budget_total - planned) > 0.5:
            errors.append(f"{video['id']}/capacity_plan.time_budget: total differs from shot duration")
        if plan["fit_status"] == "duration_mismatch" and ready:
            errors.append(f"{video['id']}: duration mismatch cannot be ready")
        if plan["fit_status"] != "duration_mismatch":
            if duration_spec["mode"] in ("exact", "range") and planned < duration_spec["min_seconds"] * 0.85:
                errors.append(f"{video['id']}: shot duration is materially below requested range")
            if planned > duration_spec["max_seconds"] * 1.15:
                errors.append(f"{video['id']}: shot duration exceeds requested range by over 15 percent")
        elif planned > duration_spec["max_seconds"] * 1.15:
            errors.append(f"{video['id']}: shot duration exceeds requested range by over 15 percent")
        shots = index(video["shots"], video["id"] + "/shots")
        previous = ""
        for shot in video["shots"]:
            where = shot["id"]
            references(shot, where)
            if shot["scene_id"] not in scenes:
                errors.append(f"{where}: unresolved scene")
            if shot["segment_id"] not in segments:
                errors.append(f"{where}: unresolved segment")
            if shot["transition"]["from_shot_id"] != previous:
                errors.append(f"{where}: transition doesn't name preceding shot")
            previous = where
            elements = index(shot["audio"] + shot["sound_cues"] + shot["actions"] + shot["overlays"],
                             where + "/elements")
            audio_map = {x["id"]: x for x in shot["audio"]}
            previous_end = 0
            for audio in sorted(shot["audio"], key=lambda x: x["start"]):
                references(audio, audio["id"])
                if audio["speaker_id"] != "narrator" and audio["speaker_id"] not in shot["character_ids"]:
                    errors.append(f"{audio['id']}: speaker not in shot")
                if audio["channel"] != "narration" and audio["speaker_id"] == "narrator":
                    errors.append(f"{audio['id']}: character voice requires character ID")
                if any(x not in shot["character_ids"] for x in audio["addressee_ids"]):
                    errors.append(f"{audio['id']}: addressee not in shot")
                if audio["start"] < previous_end - 0.001:
                    errors.append(f"{audio['id']}: overlapping spoken lines")
                previous_end = max(previous_end, audio["end"])
                count = len(re.sub(r"[\s，。！？；：、,.!?;:“”‘’《》…—]", "", audio["text"]))
                if audio["channel"] == "singing" and not audio["performance"].strip():
                    errors.append(f"{audio['id']}: singing requires phrasing and timing guidance")
                if (audio["channel"] != "singing" and shot["timing_status"] == "estimated"
                        and count > 5 * (audio["end"] - audio["start"]) + 1):
                    errors.append(f"{audio['id']}: estimated speech exceeds five characters/sec")
            for element in elements.values():
                if not 0 <= element["start"] < element["end"] <= shot["duration_seconds"]:
                    errors.append(f"{element['id']}: invalid time range")
                references(element, element["id"])
                if "anchor" in element:
                    anchor = element["anchor"]
                    if anchor["audio_id"]:
                        audio = audio_map.get(anchor["audio_id"])
                        if not audio or not anchor["quote"] or audio["text"].count(anchor["quote"]) < anchor["occurrence"]:
                            errors.append(f"{element['id']}: invalid text anchor")
                    elif anchor["quote"]:
                        errors.append(f"{element['id']}: quote without audio reference")
            shot["_element_ids"] = set(elements)
        for segment in segments.values():
            focused = {x["focus"] for x in segment["coverage"]}
            if not set(segment["teaching_focus"]).issubset(focused):
                errors.append(f"{segment['id']}: uncovered teaching focus")
            for coverage in segment["coverage"]:
                shot = shots.get(coverage["shot_id"])
                if not shot or shot["segment_id"] != segment["id"]:
                    errors.append(f"{segment['id']}: coverage points outside segment")
                elif not set(coverage["element_ids"]).issubset(shot["_element_ids"]):
                    errors.append(f"{segment['id']}: coverage refers to missing visible/audible element")
        for shot in shots.values():
            shot.pop("_element_ids", None)
        if is_math and "math_design" in video:
            design = video["math_design"]
            if design["learning_stage"] != stages[video["type"]]:
                errors.append(f"{video['id']}: math stage/type mismatch")
            references(design["curriculum_basis"], video["id"] + "/curriculum_basis")
            for claim_id in design["math_claim_ids"]:
                if claim_id not in claims or claims[claim_id]["kind"] not in (
                        "mathematical_fact", "mathematical_derivation"):
                    errors.append(f"{video['id']}: invalid math claim {claim_id}")
            for representation in index(design["representations"], "representations").values():
                shot = shots.get(representation["shot_id"])
                if not shot:
                    errors.append(f"{representation['id']}: unresolved representation shot")
                    continue
                visual_ids = {x["id"] for x in shot["actions"] + shot["overlays"]}
                if not set(representation["element_ids"]).issubset(visual_ids):
                    errors.append(f"{representation['id']}: representation needs same-shot visual elements")
                if (representation["kind"] in ("number", "coordinate")
                        and representation["rendering"] == "verified_scene"):
                    errors.append(f"{representation['id']}: exact notation requires controlled rendering")
            for window in design["observation_windows"]:
                shot = shots.get(window["shot_id"])
                if not shot or not 0 <= window["start"] < window["end"] <= shot["duration_seconds"]:
                    errors.append(f"{video['id']}: invalid observation window")
                elif window["mode"] == "silent" and any(
                        max(window["start"], a["start"]) < min(window["end"], a["end"])
                        for a in shot["audio"]):
                    errors.append(f"{video['id']}: silent observation overlaps voice")
            if ready:
                checks = {c["id"]: c for c in data["audit"]["checks"]}
                for kind in ("curriculum", "mathematics", "disclosure", "representation", "timing", "continuity"):
                    check_id = f"{video['id']}_math_{kind}"
                    check = checks.get(check_id)
                    if not check or check["result"] != "pass" or not check["evidence"].strip():
                        errors.append(f"{video['id']}: missing successful semantic review {check_id}")
        if is_general and ready:
            checks = {c["id"]: c for c in data["audit"]["checks"]}
            for kind in ("curriculum", "accuracy", "reasoning", "representation", "timing", "transfer"):
                check_id = f"{video['id']}_{data['subject']}_{kind}"
                check = checks.get(check_id)
                if not check or check["result"] != "pass" or not check["evidence"].strip():
                    errors.append(f"{video['id']}: missing successful semantic review {check_id}")
        if ready:
            checks = {c["id"]: c for c in data["audit"]["checks"]}
            check_id = f"{video['id']}_capacity_pacing"
            check = checks.get(check_id)
            if not check or check["result"] != "pass" or not check["evidence"].strip():
                errors.append(f"{video['id']}: missing successful capacity/pacing review {check_id}")
        if ready and video["type"] in ("biography", "background"):
            speakers = {x["speaker_id"] for shot in video["shots"] for x in shot["audio"]
                        if x["channel"] == "dialogue" and x["addressee_ids"]}
            if len(speakers) < 2:
                errors.append(f"{video['id']}: required interaction missing")
    if ready:
        for path in ("脚本.md", "镜头表.csv", "audit.json"):
            if path not in file_map:
                errors.append(f"ready: missing {path}")
        if "audit.json" in file_map and load(safe_path(root, "audit.json")) != data["audit"]:
            errors.append("audit.json: differs from delivery audit")
        if data["audit"]["downstream_tested"] and data["decisions"]["downstream_compatibility"] != "tested":
            errors.append("audit: downstream status mismatch")
    return errors


def stringify(value):
    if isinstance(value, list):
        return "；".join(str(x) for x in value)
    return str(value)


def render_text(data):
    lines = [f"# 《{data['course']['title']}》视频脚本", "",
             f"课程ID：{data['course']['course_id']}。学科：{data['subject']}。状态：{data['status']}。", "",
             "时长为脚本估算；配音后按文字锚点复对齐。"]
    lines += ["", "## 输入与设计决定", "", "```json",
              json.dumps(data["decisions"]["input_resolutions"], ensure_ascii=False, indent=2), "```"]
    columns = ["视频ID", "视频名称", "片段ID", "片段描述", "教学重点", "镜头ID", "时长",
               "分镜图职责", "画面", "旁白", "独白", "对白", "演唱", "配乐", "环境声", "音效",
               "贴片文案与时序", "参考文献",
               "角色ID", "姓名字号", "朝代", "身份", "年龄", "衣着需求", "衣着依据",
               "神态动作", "体态", "场景ID", "景别", "视角", "运镜", "光线", "室内外", "季节", "氛围",
               "建筑需求", "建筑依据", "山水需求", "山水依据", "动植物需求", "动植物依据",
               "道具ID", "交通工具需求", "交通工具依据", "生活用品需求", "生活用品依据",
               "文具需求", "文具依据", "生产工具需求", "生产工具依据", "摆件需求", "摆件依据",
               "其他需求", "其他依据", "时序锚点", "连续性", "验收要点",
               "学科", "教学环节", "讲解边界", "数学命题", "数学画面规格", "观察窗口"]
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns)
    writer.writeheader()
    characters = {x["id"]: x for x in data["assets"]["characters"]}
    scenes = {x["id"]: x for x in data["assets"]["scenes"]}
    props = {x["id"]: x for x in data["assets"]["props"]}
    for video in data["videos"]:
        lines += ["", f"## {video['id']}：{video['title']}", "",
                  f"类型：{video['type']}；节点：{video['placement']}。",
                  f"功能：{video['purpose']}", f"认知落点：{video['cognitive_anchor']}", "",
                  "制作边界：" + stringify(video["production_boundaries"]),
                  "时长要求：" + json.dumps(video["duration_spec"], ensure_ascii=False),
                  "内容容量与节奏规划：" + json.dumps(video["capacity_plan"], ensure_ascii=False)]
        lines += ["", "验收：" + json.dumps(video["acceptance"], ensure_ascii=False)]
        design = video.get("math_design")
        if design:
            lines += ["", "### 数学教学设计", "", "```json",
                      json.dumps(design, ensure_ascii=False, indent=2), "```"]
        segments = {x["id"]: x for x in video["segments"]}
        for segment in video["segments"]:
            lines += ["", f"### 片段 {segment['id']}", "", segment["description"],
                      "教学重点：" + stringify(segment["teaching_focus"]),
                      "覆盖：" + json.dumps(segment["coverage"], ensure_ascii=False)]
            for shot in video["shots"]:
                if shot["segment_id"] != segment["id"]:
                    continue
                lines += ["", f"#### 镜头 {shot['id']}（{shot['duration_seconds']}秒，{shot['timing_status']}）",
                          "", "画面：" + shot["visual"],
                          "景别：" + shot["camera"]["framing"],
                          "视角：" + shot["camera"]["angle"],
                          "运镜：" + shot["camera"]["movement"],
                          "氛围：" + shot["atmosphere"]]
                for key, title in (("audio", "人声（含演唱）"), ("sound_cues", "配乐与音效"),
                                   ("actions", "动作"), ("overlays", "贴片")):
                    lines += ["", title + "：" + json.dumps(shot[key], ensure_ascii=False)]
                lines += ["", "连续性：" + json.dumps(shot["transition"], ensure_ascii=False),
                          "验收：" + json.dumps(shot["acceptance"], ensure_ascii=False),
                          "角色：" + stringify(shot["character_ids"]) + "；场景：" + shot["scene_id"]
                          + "；道具：" + stringify(shot["prop_ids"]),
                          "证据命题：" + stringify(shot["claim_ids"]),
                          "参考文件：" + stringify(shot["reference_files"])]
        for shot in video["shots"]:
            segment = segments[shot["segment_id"]]
            chars = [characters[x] for x in shot["character_ids"]]
            scene = scenes[shot["scene_id"]]
            items = [props[x] for x in shot["prop_ids"]]
            spoken = lambda channel: "；".join(
                f"{a['start']}-{a['end']}s {a['speaker_id']}：{a['text']}"
                + (f" [表演：{a['performance']}]" if a["performance"] else "")
                for a in shot["audio"] if a["channel"] == channel)
            sounds = lambda kind: json.dumps(
                [x for x in shot["sound_cues"] if x["kind"] == kind], ensure_ascii=False)
            row = {
                "视频ID": video["id"], "视频名称": video["title"], "片段ID": segment["id"],
                "片段描述": segment["description"], "教学重点": stringify(segment["teaching_focus"]),
                "镜头ID": shot["id"], "时长": shot["duration_seconds"],
                "分镜图职责": "下游视频Agent生成", "画面": shot["visual"],
                "旁白": spoken("narration"), "独白": spoken("monologue"), "对白": spoken("dialogue"),
                "演唱": spoken("singing"), "配乐": sounds("music"),
                "环境声": sounds("ambience"), "音效": sounds("sfx"),
                "贴片文案与时序": json.dumps(shot["overlays"], ensure_ascii=False),
                "参考文献": stringify(shot["claim_ids"]), "角色ID": stringify(shot["character_ids"]),
                "场景ID": shot["scene_id"], "道具ID": stringify(shot["prop_ids"]),
                "神态动作": json.dumps(shot["actions"], ensure_ascii=False),
                "体态": stringify([c["appearance"] for c in chars]),
                "景别": shot["camera"]["framing"], "视角": shot["camera"]["angle"],
                "运镜": shot["camera"]["movement"], "光线": scene["lighting"],
                "室内外": scene["interior_exterior"], "季节": scene["season"],
                "氛围": shot["atmosphere"], "建筑需求": scene["architecture"],
                "山水需求": scene["landscape"], "动植物需求": scene["flora_fauna"],
                "时序锚点": json.dumps(shot["actions"] + shot["overlays"] + shot["sound_cues"], ensure_ascii=False),
                "连续性": json.dumps(shot["transition"], ensure_ascii=False),
                "验收要点": json.dumps(shot["acceptance"], ensure_ascii=False),
                "学科": data["subject"], "教学环节": design["learning_stage"] if design else video["placement"],
                "讲解边界": json.dumps(design["disclosure"], ensure_ascii=False) if design else "",
                "数学命题": stringify(design["math_claim_ids"]) if design else "",
                "数学画面规格": json.dumps([x for x in design["representations"]
                                             if x["shot_id"] == shot["id"]], ensure_ascii=False) if design else "",
                "观察窗口": json.dumps([x for x in design["observation_windows"]
                                         if x["shot_id"] == shot["id"]], ensure_ascii=False) if design else "",
            }
            for label, key in (("姓名字号", "name"), ("朝代", "dynasty"), ("身份", "identity"),
                               ("年龄", "age"), ("衣着需求", "wardrobe")):
                row[label] = stringify([c[key] for c in chars]) or "无人入镜"
            row["衣着依据"] = stringify([f"{c['id']} {stringify(c['claim_ids'])} {stringify(c['reference_files'])}" for c in chars])
            for label in ("建筑依据", "山水依据", "动植物依据"):
                row[label] = stringify(scene["claim_ids"] + scene["reference_files"])
            for label, category in (("交通工具", "transport"), ("生活用品", "daily"), ("文具", "stationery"),
                                     ("生产工具", "production"), ("摆件", "decoration"), ("其他", "other")):
                selected = [p for p in items if p["category"] == category]
                row[label + "需求"] = stringify([p["description"] for p in selected]) or "无"
                row[label + "依据"] = stringify([f"{p['id']} {stringify(p['claim_ids'])} {stringify(p['reference_files'])}" for p in selected]) or "不适用"
            writer.writerow(row)
    for key, title in (("assets", "物料完整定义"), ("sources", "证据来源"), ("claims", "证据命题")):
        lines += ["", "## " + title, "", "```json",
                  json.dumps(data[key], ensure_ascii=False, indent=2), "```"]
    if data["failures"]:
        lines += ["", "## 恢复条件", "", json.dumps(data["failures"], ensure_ascii=False, indent=2)]
    return "\n".join(lines) + "\n", buffer.getvalue()


def render(delivery_path):
    data = load(delivery_path)
    schema = load(SKILL / "assets/templates/delivery.schema.json")
    errors = schema_errors(data, schema, schema)
    if errors:
        raise ValueError("\n".join(errors))
    markdown, table = render_text(data)
    root = delivery_path.parent
    outputs = {
        "脚本.md": ("script", markdown),
        "镜头表.csv": ("shot_table", table),
        "audit.json": ("audit", json.dumps(data["audit"], ensure_ascii=False, indent=2) + "\n"),
    }
    files = [x for x in data["files"] if x["path"] not in outputs]
    for path, (kind, text) in outputs.items():
        raw = text.encode("utf-8")
        (root / path).write_bytes(raw)
        files.append({"path": path, "kind": kind, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()})
    data["files"] = files
    delivery_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return {"generated": list(outputs), "files": len(files)}


def verify_bundle():
    manifest = load(SKILL / "assets/bundle-manifest.json")
    errors = file_errors(SKILL, manifest["files"])
    listed = {x["path"] for x in manifest["files"]}
    actual = {x.relative_to(SKILL).as_posix() for x in SKILL.rglob("*")
              if x.is_file() and x.name not in ("bundle-manifest.json", ".DS_Store") and "__pycache__" not in x.parts}
    if listed != actual:
        errors.append("bundle: file inventory mismatch")
    rules = load(SKILL / "assets/history/rules.json")
    if len(rules["records"]) != 499:
        errors.append("bundle: history record count mismatch")
    text = (SKILL / "脚本模块.md").read_text()
    for target in re.findall(r"\]\(([^)]+)\)", text):
        if "://" not in target and not safe_path(SKILL, target).exists():
            errors.append(f"skill: broken link {target}")
    for path in actual:
        if pathlib.Path(path).suffix in (".md", ".json"):
            content = (SKILL / path).read_text()
            if re.search(r"/Users/|bytedance\.larkoffice\.com|my\.feishu\.cn|\"file_token\"\s*:", content):
                errors.append(f"{path}: machine-specific or private access reference")
    return errors


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("verify-bundle")
    look = sub.add_parser("lookup")
    look.add_argument("--dynasty", default="")
    look.add_argument("--query", default="")
    look.add_argument("--limit", type=int, default=8)
    for name in ("validate", "render"):
        command = sub.add_parser(name)
        command.add_argument("--delivery", type=pathlib.Path, required=True)
    args = ap.parse_args()
    if args.command == "lookup":
        records = load(SKILL / "assets/history/rules.json")["records"]
        matches = [r for r in records if (not args.dynasty or args.dynasty in r["fields"]["朝代"])
                   and (not args.query or args.query in json.dumps(r, ensure_ascii=False))]
        print(json.dumps({"matched": len(matches), "records": matches[:args.limit]}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "render":
        print(json.dumps(render(args.delivery), ensure_ascii=False))
        return 0
    errors = verify_bundle() if args.command == "verify-bundle" else validate(args.delivery)
    print(json.dumps({"ok": not errors, "errors": errors}, ensure_ascii=False, indent=2))
    return int(bool(errors))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, KeyError, TypeError, OSError) as exception:
        print(json.dumps({"ok": False, "error": str(exception)}, ensure_ascii=False))
        raise SystemExit(1)
