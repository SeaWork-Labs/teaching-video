"""Contract and export checks, not a production or historical review."""
import copy
import csv
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
BASE = ROOT
SKILL = ROOT.parent / "chinese-math-course-video-script"
spec = importlib.util.spec_from_file_location("skill_tools", SKILL / "scripts/skill_tools.py")
tools = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tools)


def fixture():
    data = tools.load(BASE / "source-fixture/delivery.json")
    data["schema_version"] = "1.2"
    data["subject"] = "chinese"
    data["decisions"]["clarifications"] = []
    data["assets"]["characters"].append({
        "id": "singer-1", "description": "合成测试画外歌者，不入画",
        "claim_ids": ["claim-staging"], "rule_ids": [], "reference_files": [],
        "person_id": "voice-person-1", "name": "画外歌者", "dynasty": "现代配唱",
        "period": "不入画", "identity": "画外配唱", "age": "成年，精确年龄未采用",
        "appearance": "不入画", "wardrobe": "不入画", "voice": "清晰、舒缓",
    })
    for shot in data["videos"][0]["shots"]:
        shot["camera"] = {"framing": "近景", "angle": "水面平视", "movement": "缓慢向右横移"}
        shot["atmosphere"] = "从容；留出观察动作的时间"
        shot["sound_cues"] = []
    shot = data["videos"][0]["shots"][0]
    shot["character_ids"] = ["singer-1"]
    shot["audio"][0].update(channel="singing", speaker_id="singer-1",
                             performance="画外独唱；约60拍/分钟，三字三拍，句尾留换气")
    for index, kind in enumerate(("music", "ambience", "sfx"), 1):
        shot["sound_cues"].append({
            "id": f"cue-{index}", "kind": kind,
            "description": {"music": "轻柔拨弦伴奏", "ambience": "细微水面声", "sfx": "短促划水声"}[kind],
            "start": 1, "end": 4 if kind == "sfx" else 8,
            "anchor": {"audio_id": "audio-1", "quote": "鹅", "edge": "start", "occurrence": 1},
            "mix": "低于人声，末尾自然减弱", "continuity": "本镜结束，不跨镜头", "claim_ids": [],
        })
    data["audit"]["checks"][0]["evidence"] = "v1.2结构测试的模拟审核标志，不是实际AI内容评估"
    return data


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        shutil.copytree(BASE / "source-fixture/evidence", self.root / "evidence")
        self.data = fixture()

    def tearDown(self):
        self.temp.cleanup()

    def check(self, data=None, render=True):
        data = self.data if data is None else data
        path = self.root / "delivery.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        if render:
            tools.render(path)
        return tools.validate(path)

    def test_singing_and_parallel_nonvocal_audio(self):
        self.assertEqual(self.check(), [])

    def test_voice_only_without_background_sounds(self):
        for shot in self.data["videos"][0]["shots"]:
            shot["sound_cues"] = []
        self.assertEqual(self.check(), [])

    def test_legacy_version_requires_explicit_migration(self):
        self.data["schema_version"] = "1.0"
        self.assertTrue(any("schema_version" in e for e in self.check(render=False)))

    def test_required_camera_atmosphere_and_sound_fields(self):
        for field in ("camera", "atmosphere", "sound_cues"):
            with self.subTest(field=field):
                data = copy.deepcopy(self.data)
                del data["videos"][0]["shots"][0][field]
                self.assertTrue(any(field in e for e in self.check(data, render=False)))

    def test_sound_cue_cannot_exceed_shot(self):
        self.data["videos"][0]["shots"][0]["sound_cues"][0]["end"] = 9
        self.assertTrue(any("cue-1: invalid time range" in e for e in self.check()))

    def test_missing_lyric_anchor_rejected(self):
        self.data["videos"][0]["shots"][0]["sound_cues"][0]["anchor"]["quote"] = "不存在的歌词"
        self.assertTrue(any("cue-1: invalid text anchor" in e for e in self.check()))

    def test_repeated_lyric_occurrence_checked(self):
        self.data["videos"][0]["shots"][0]["sound_cues"][0]["anchor"]["occurrence"] = 4
        self.assertTrue(any("cue-1: invalid text anchor" in e for e in self.check()))

    def test_duplicate_cue_id_rejected(self):
        self.data["videos"][0]["shots"][0]["sound_cues"][0]["id"] = "action-1"
        self.assertTrue(any("duplicate ID" in e for e in self.check()))

    def test_sound_claim_reference_checked(self):
        self.data["videos"][0]["shots"][0]["sound_cues"][0]["claim_ids"] = ["missing-claim"]
        self.assertTrue(any("unresolved missing-claim" in e for e in self.check()))

    def test_singing_performance_required(self):
        self.data["videos"][0]["shots"][0]["audio"][0]["performance"] = " "
        self.assertTrue(any("singing requires" in e for e in self.check()))

    def test_singing_uses_own_timing_not_speech_rate(self):
        audio = self.data["videos"][0]["shots"][0]["audio"][0]
        audio["text"] = "鹅" * 20
        self.assertEqual(self.check(), [])
        audio.update(channel="narration", speaker_id="narrator")
        self.assertTrue(any("five characters/sec" in e for e in self.check()))

    def test_singing_requires_registered_character(self):
        self.data["videos"][0]["shots"][0]["audio"][0]["speaker_id"] = "narrator"
        self.assertTrue(any("character voice requires" in e for e in self.check()))

    def test_overlapping_vocals_still_rejected(self):
        shot = self.data["videos"][0]["shots"][0]
        extra = copy.deepcopy(shot["audio"][0])
        extra.update(id="other-vocal", channel="narration", speaker_id="narrator")
        shot["audio"].append(extra)
        self.assertTrue(any("overlapping spoken" in e for e in self.check()))

    def test_sound_cue_can_be_coverage_element(self):
        self.data["videos"][0]["segments"][0]["coverage"][0].update(
            shot_id="shot-1", element_ids=["cue-2"])
        self.assertEqual(self.check(), [])

    def test_nonvocal_data_does_not_leak_to_spoken_text(self):
        markdown, table = tools.render_text(self.data)
        rows = list(csv.DictReader(io.StringIO(table)))
        self.assertEqual(len(rows[0]), 63)
        self.assertEqual(rows[0]["旁白"], "")
        self.assertIn("鹅，鹅，鹅。", rows[0]["演唱"])
        self.assertNotIn("轻柔拨弦伴奏", rows[0]["演唱"])
        self.assertIn("轻柔拨弦伴奏", rows[0]["配乐"])
        self.assertEqual(json.loads(rows[0]["环境声"])[0]["kind"], "ambience")
        self.assertEqual(json.loads(rows[0]["音效"])[0]["kind"], "sfx")
        self.assertIn("配乐与音效", markdown)
        self.assertIn("cue-1", rows[0]["时序锚点"])

    def test_camera_and_atmosphere_export_from_dedicated_fields(self):
        markdown, table = tools.render_text(self.data)
        row = next(csv.DictReader(io.StringIO(table)))
        shot = self.data["videos"][0]["shots"][0]
        self.assertEqual(row["景别"], shot["camera"]["framing"])
        self.assertEqual(row["视角"], shot["camera"]["angle"])
        self.assertEqual(row["运镜"], shot["camera"]["movement"])
        self.assertEqual(row["氛围"], shot["atmosphere"])
        self.assertNotEqual(row["氛围"], self.data["assets"]["scenes"][0]["description"])
        self.assertIn("运镜：缓慢向右横移", markdown)

    def test_hash_tampering_rejected(self):
        self.assertEqual(self.check(), [])
        (self.root / "镜头表.csv").write_text("tampered", encoding="utf-8")
        errors = tools.validate(self.root / "delivery.json")
        self.assertTrue(any("sha256 mismatch" in e for e in errors))

    def test_image_reference_remains_rejected(self):
        self.data["files"][0]["kind"] = "reference_image"
        self.assertTrue(any("invalid enum" in e for e in self.check(render=False)))

    def test_duration_mismatch_cannot_be_ready(self):
        self.data["videos"][0]["capacity_plan"]["fit_status"] = "duration_mismatch"
        self.assertTrue(any("duration mismatch cannot be ready" in e for e in self.check()))

    def test_materially_underfilled_requested_range_rejected(self):
        video = self.data["videos"][0]
        video["duration_spec"] = {"raw_request": "1—2分钟", "min_seconds": 60,
                                   "max_seconds": 120, "planning_target_seconds": 90,
                                   "mode": "range", "origin": "user"}
        video["target_duration_seconds"] = 90
        self.assertTrue(any("materially below requested range" in e for e in self.check()))

    def test_capacity_budget_must_cover_each_segment(self):
        self.data["videos"][0]["capacity_plan"]["time_budget"][0]["segment_id"] = "missing-segment"
        self.assertTrue(any("must cover every segment" in e for e in self.check()))


def math_fixture(root):
    """Synthetic, internally consistent count example; not a user-approved lesson."""
    data = fixture()
    data["subject"] = "math"
    data["course"] = {
        "course_id": "math-count-fixture", "title": "封闭路径等距植树",
        "text": "周长十二米的闭合路径，每隔两米种一棵树。起点种树，闭合时不重复种。",
        "teaching_goals": ["通过闭合操作理解树与间隔一一对应"], "locked_fields": {},
    }
    source_text = "合成测试题面：周长十二米，间距两米，闭合时不重复计起点。只验证合同，不代表实际教材来源。"
    (root / "evidence/text.txt").write_text(source_text, encoding="utf-8")
    data["sources"][0].update(title="合成数学测试题面", excerpt=source_text, locator="测试构造", retrieved_on="2026-11-03")
    raw = source_text.encode("utf-8")
    data["files"] = [{"path": "evidence/text.txt", "kind": "evidence", "bytes": len(raw),
                      "sha256": hashlib.sha256(raw).hexdigest()}]
    data["claims"] = [{
        "id": "math-count", "kind": "mathematical_derivation",
        "statement": "闭合路径上六个两米间隔对应六棵树", "scope": "十二米闭合路径的等距模型",
        "source_ids": ["source-text"], "support": "12/2=6个间隔；每段起点各对应一棵，终点回到起点，不再加一棵。",
        "uncertainty": "仅用于合成合同测试；不声称已验证教材或画面",
    }, {"id": "math-staging", "kind": "visual_convention", "statement": "俯视模型演示",
        "scope": "虚构演示场景", "source_ids": [], "support": "为显示路径与计数作构图设计", "uncertainty": ""}]
    data["assets"]["characters"] = []
    data["assets"]["props"] = []
    scene = data["assets"]["scenes"][0]
    scene.update(id="scene-model", description="中性背景上的闭合路径模型", claim_ids=["math-staging"],
                 dynasty="现代示意，无历史复原", period="不适用", region="非实景模型", interior_exterior="interior",
                 season="不适用", time_of_day="不适用", lighting="均匀无投影干扰", architecture="无", landscape="无",
                 flora_fauna="六个树形标记作为数学符号，不呈现植物细节", spatial_layout="俯视路径，起点在正上方")
    video = data["videos"][0]
    video.update(title="回到起点", type="math_explanation", placement="concept_instruction",
                 content_scope="knowledge_scenario", text_selection="", purpose="讲清闭合计数关系",
                 cognitive_anchor="末段终点回到已种起点", production_boundaries=["模型不表现真实种植工艺"],
                 target_duration_seconds=24)
    video["shots"] = video["shots"][:2]
    focus = data["course"]["teaching_goals"][0]
    video["segments"] = [{"id": "segment-1", "description": "六段依次闭合", "teaching_focus": [focus],
                          "coverage": [{"focus": focus, "shot_id": "shot-2", "element_ids": ["action-2", "overlay-2"],
                                        "observable_evidence": "回到起点不添加第七棵，显示六段对应六棵"}]}]
    video["duration_spec"] = {"raw_request": "24秒", "min_seconds": 24,
                               "max_seconds": 24, "planning_target_seconds": 24,
                               "mode": "exact", "origin": "user"}
    video["capacity_plan"] = {
        "learning_load": "理解闭合路径终点回到起点，因此六个间隔对应六棵树。",
        "must_cover": [{"point": focus, "depth": "demonstrate", "segment_id": "segment-1"}],
        "deferred_or_omitted": ["不影响闭合计数判断的背景补充"],
        "pace_strategy": "先正常解释条件，再留出闭合观察和操作停顿。",
        "time_budget": [{"segment_id": "segment-1", "seconds": 24,
                          "speech_seconds": 16, "observation_seconds": 4,
                          "action_pause_seconds": 4,
                          "reason": "需要完整呈现路径闭合、回到起点和计数结论。"}],
        "fit_status": "fit",
    }
    narrations = ["每隔两米种一棵树，沿着花坛继续。", "回到起点，这里已经有树了。六个间隔对应六棵树。"]
    for i, shot in enumerate(video["shots"], 1):
        shot.update(id=f"shot-{i}", segment_id="segment-1", duration_seconds=12, timing_status="estimated",
                    visual="俯视十二米闭合路径，六个等距标记依次出现；末段终点回到起点，不加新标记。",
                    camera={"framing": "全景", "angle": "正俯视", "movement": "固定"},
                    atmosphere="清晰、从容，以高亮提示操作进度", character_ids=[], scene_id="scene-model",
                    prop_ids=[], claim_ids=["math-count", "math-staging"], reference_files=[], sound_cues=[])
        shot["audio"] = [{"id": f"audio-{i}", "channel": "narration", "speaker_id": "narrator", "addressee_ids": [],
                          "text": narrations[i - 1], "performance": "清晰解释，末尾留观察时间", "start": 0, "end": 8,
                          "claim_ids": ["math-count"]}]
        anchor = {"audio_id": f"audio-{i}", "quote": "两米" if i == 1 else "起点", "edge": "start", "occurrence": 1}
        shot["actions"] = [{"id": f"action-{i}", "description": "按路径高亮对应间隔和起点，闭合处不增加标记",
                            "start": 0, "end": 10, "mode": "parallel", "anchor": anchor}]
        shot["overlays"] = [{"id": f"overlay-{i}", "text": "每段2米" if i == 1 else "12 ÷ 2 = 6（棵）",
                             "purpose": "显示条件" if i == 1 else "对应计数结果", "start": 2, "end": 12,
                             "anchor": anchor, "claim_ids": ["math-count"]}]
        shot["transition"] = {"from_shot_id": "" if i == 1 else "shot-1", "time_change": "连续",
                              "spatial_continuity": "同一路径同一起点", "character_state": "无人", "prop_state": "计数进度承接"}
        shot["acceptance"] = {"must_achieve": ["模型数量和算式一致"], "unacceptable": ["重复计算闭合起点"], "flexible": ["背景颜色"]}
    video["acceptance"] = video["shots"][1]["acceptance"]
    video["math_design"] = {
        "learning_stage": "explanation",
        "curriculum_basis": {"positioning": "已理解等距与除法的学习者；不指定教材版本",
                             "prerequisites": ["等距", "除法"], "source_ids": ["source-text"],
                             "basis_note": "本题条件与前置操作的分析；合成测试不推定真实年级"},
        "core_question": "闭合时是否还要增加一棵树？", "learning_outcome": focus,
        "entry_route": "manipulation", "route_reason": "用闭合操作解释终点与起点重合",
        "disclosure": {"show": ["十二米、两米间隔、六棵和闭合计数理由"], "withhold": [],
                       "next_class_step": "比较不闭合路径的端点条件"},
        "math_claim_ids": ["math-count"],
        "representations": [{"id": f"rep-{i}", "shot_id": f"shot-{i}", "element_ids": [f"action-{i}", f"overlay-{i}"],
                              "kind": "model", "specification": "六个等距位置，路径坐标按弧长0、2、4、6、8、10米标记；12米回0米。",
                              "invariants": ["总周长十二米", "相邻沿路径距离两米", "终点与起点同一位置"],
                              "rendering": "controlled_animation", "verification": "逐个检查六个位置，确认闭合后仍为六个标记"}
                             for i in (1, 2)],
        "observation_windows": [{"shot_id": "shot-2", "start": 8, "end": 12,
                                 "purpose": "观察闭合起点与六棵对应", "mode": "silent"}],
    }
    data["decisions"]["input_resolutions"] = [{"field": "text", "value": data["course"]["text"],
                                               "origin": "user", "reason": "合成测试输入"}]
    data["decisions"]["type_reason"] = "合成任务要求完整讲解"
    data["audit"]["checks"] = [{"id": f"video-1_math_{kind}", "location": "videos[0]",
                                "result": "pass", "evidence": "模拟审稿记录，仅测合同字段；不代表实际内容评估"}
                               for kind in ("curriculum", "mathematics", "disclosure", "representation", "timing", "continuity")]
    data["audit"]["checks"].append({"id": "video-1_capacity_pacing", "location": "videos[0]",
                                     "result": "pass", "evidence": "模拟容量与节奏审稿记录，仅测合同字段；不代表实际内容评估"})
    return data


class MathTests(ContractTests):
    # Inherit the setup/check helpers, not the Chinese-specific regression cases.
    def setUp(self):
        super().setUp()
        self.data = math_fixture(self.root)

    def test_math_without_author_edition_or_characters(self):
        self.assertEqual(self.check(), [])

    def test_four_math_stages(self):
        for kind, stage, placement in (
                ("math_intro", "introduction", "lesson_opening"),
                ("math_explanation", "explanation", "concept_instruction"),
                ("math_problem", "problem_solving", "problem_solving"),
                ("math_review", "review", "review_transfer")):
            with self.subTest(kind=kind):
                self.data["videos"][0].update(type=kind, placement=placement)
                self.data["videos"][0]["math_design"]["learning_stage"] = stage
                self.assertEqual(self.check(), [])

    def test_math_long_text_is_not_a_chinese_excerpt(self):
        self.data["course"]["text"] *= 5
        self.assertEqual(self.check(), [])

    def test_math_allows_three_videos_of_same_type(self):
        original = self.data["videos"][0]
        for suffix in ("-b", "-c"):
            clone = copy.deepcopy(original)
            ids = {clone["id"]} | {s["id"] for s in clone["segments"]} | {s["id"] for s in clone["shots"]}
            ids |= {e["id"] for s in clone["shots"] for key in ("audio", "actions", "overlays") for e in s[key]}
            ids |= {r["id"] for r in clone["math_design"]["representations"]}

            def rename(value):
                if isinstance(value, dict):
                    return {k: rename(v) for k, v in value.items()}
                if isinstance(value, list):
                    return [rename(v) for v in value]
                return value + suffix if isinstance(value, str) and value in ids else value

            clone = rename(clone)
            self.data["videos"].append(clone)
            for check in copy.deepcopy(self.data["audit"]["checks"][:7]):
                check["id"] = check["id"].replace("video-1_math", f"video-1{suffix}_math")
                check["id"] = check["id"].replace("video-1_capacity_pacing", f"video-1{suffix}_capacity_pacing")
                self.data["audit"]["checks"].append(check)
        self.assertEqual(self.check(), [])

    def test_subject_type_mismatch_rejected(self):
        self.data["subject"] = "chinese"
        self.assertTrue(any("subject/type" in e for e in self.check()))

    def test_missing_math_design_rejected(self):
        del self.data["videos"][0]["math_design"]
        self.assertTrue(any("missing math_design" in e for e in self.check()))

    def test_math_stage_mismatch_rejected(self):
        self.data["videos"][0]["math_design"]["learning_stage"] = "review"
        self.assertTrue(any("stage/type" in e for e in self.check()))

    def test_math_source_reference_checked(self):
        self.data["videos"][0]["math_design"]["curriculum_basis"]["source_ids"] = ["missing-source"]
        self.assertTrue(any("unresolved missing-source" in e for e in self.check()))

    def test_math_claim_kind_checked(self):
        self.data["videos"][0]["math_design"]["math_claim_ids"] = ["math-staging"]
        self.assertTrue(any("invalid math claim" in e for e in self.check()))

    def test_math_fact_requires_source(self):
        self.data["claims"][0].update(kind="mathematical_fact", source_ids=[])
        self.assertTrue(any("no supporting source" in e for e in self.check()))

    def test_representation_requires_same_shot_visual_element(self):
        for element in ("action-2", "audio-1"):
            self.data["videos"][0]["math_design"]["representations"][0]["element_ids"] = [element]
            self.assertTrue(any("same-shot visual" in e for e in self.check()))

    def test_formula_cannot_delegate_to_generated_scene(self):
        self.data["videos"][0]["math_design"]["representations"][0].update(kind="number", rendering="verified_scene")
        self.assertTrue(any("controlled rendering" in e for e in self.check()))

    def test_observation_window_time_bounds(self):
        self.data["videos"][0]["math_design"]["observation_windows"][0]["end"] = 13
        self.assertTrue(any("invalid observation" in e for e in self.check()))

    def test_silent_observation_cannot_overlap_speech(self):
        self.data["videos"][0]["math_design"]["observation_windows"][0]["start"] = 6
        self.assertTrue(any("silent observation overlaps" in e for e in self.check()))

    def test_each_math_review_required(self):
        for index in range(6):
            data = copy.deepcopy(self.data)
            del data["audit"]["checks"][index]
            self.assertTrue(any("missing successful semantic" in e for e in self.check(data)))

    def test_math_exports_include_full_specification(self):
        markdown, table = tools.render_text(self.data)
        rows = list(csv.DictReader(io.StringIO(table)))
        self.assertEqual(len(rows[0]), 63)
        self.assertEqual(rows[0]["学科"], "math")
        self.assertIn("闭合", markdown)
        self.assertEqual(json.loads(rows[0]["数学画面规格"])[0]["id"], "rep-1")
        self.assertEqual(json.loads(rows[1]["观察窗口"])[0]["start"], 8)


class FallbackTests(ContractTests):
    def setUp(self):
        super().setUp()
        self.data["decisions"]["clarifications"] = [{"id": "q-1", "fields": ["teaching_goals"],
            "question": "希望学生观察动作还是了解写作背景？", "reply": "你来定", "outcome": "delegated"}]
        self.data["decisions"]["input_resolutions"].append({
            "field": "teaching_goals", "value": self.data["course"]["teaching_goals"],
            "origin": "ai_design", "reason": "结合已给原文的动作线，选完整景物演绎作为本次教学设计",
            "source_ids": ["source-text"], "clarification_id": "q-1"})

    def test_delegated_goals_continue_with_evidence(self):
        self.assertEqual(self.check(), [])

    def test_declined_unclear_partial_no_answer_can_continue(self):
        for outcome in ("declined", "unclear", "partial", "no_answer"):
            with self.subTest(outcome=outcome):
                self.data["decisions"]["clarifications"][0]["outcome"] = outcome
                self.assertEqual(self.check(), [])

    def test_missing_confirmation_is_not_a_delivery_field(self):
        self.assertEqual(self.check(), [])
        self.assertNotIn("production_confirmed", self.data)

    def test_research_fallback_without_evidence_rejected(self):
        self.data["decisions"]["input_resolutions"][-1]["source_ids"] = []
        self.assertTrue(any("fallback requires research" in e for e in self.check()))

    def test_unresolved_queried_goal_rejected(self):
        self.data["decisions"]["input_resolutions"].pop()
        self.assertTrue(any("unresolved clarification" in e for e in self.check()))

    def test_fake_empty_reply_rejected(self):
        self.data["decisions"]["clarifications"][0]["reply"] = ""
        self.assertTrue(any("missing actual reply" in e for e in self.check()))

    def test_dangling_clarification_rejected(self):
        self.data["decisions"]["input_resolutions"][-1]["clarification_id"] = "q-missing"
        self.assertTrue(any("invalid clarification" in e for e in self.check()))

    def test_teaching_goal_not_allowed_as_default(self):
        self.data["decisions"]["input_resolutions"][-1]["origin"] = "ai_default"
        self.assertTrue(any("unresearched default" in e for e in self.check()))

    def test_locked_text_preserved_during_fallback(self):
        self.data["course"]["text"] += "擅自补写"
        self.assertTrue(any("locked field changed" in e for e in self.check()))


if __name__ == "__main__":
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for cls in (ContractTests, MathTests, FallbackTests):
        # Run inherited regressions once, against the original Chinese fixture.
        for name in sorted(cls.__dict__):
            if name.startswith("test_"):
                suite.addTest(cls(name))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {
        "delivery_schema_version": "1.2", "date": "2026-11-03", "tests_run": result.testsRun,
        "passed": result.wasSuccessful(), "failures": len(result.failures), "errors": len(result.errors),
        "scope": "v1.1语文18项回归、数学合同/63列导出、询问后研究兜底记录；均为合成输入测试",
        "not_verified": ["定稿逐条史实", "多课真实生成质量", "真实下游映射", "配音演唱与成片"],
    }
    for path in (ROOT / "contract-checks.json",):
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if result.wasSuccessful():
        destination = ROOT / "chinese-fixture"
        destination.mkdir(exist_ok=True)
        shutil.copytree(BASE / "source-fixture/evidence", destination / "evidence", dirs_exist_ok=True)
        path = destination / "delivery.json"
        path.write_text(json.dumps(fixture(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tools.render(path)
        assert not tools.validate(path)
        destination = ROOT / "math-fixture"
        (destination / "evidence").mkdir(parents=True, exist_ok=True)
        path = destination / "delivery.json"
        path.write_text(json.dumps(math_fixture(destination), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tools.render(path)
        assert not tools.validate(path)
    raise SystemExit(0 if result.wasSuccessful() else 1)
