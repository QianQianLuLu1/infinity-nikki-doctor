"""Player-facing routing and advice, no hardware access."""
import unittest

from scripts.triage_planner import plan
from scripts.report_decision import prepare_delivery
from scripts.validate import validate_symptom


class ScenarioTests(unittest.TestCase):
    def test_first_question_can_route_to_performance_without_a_hint(self):
        question = plan(None, None, {}, False)["questions"][0]
        self.assertEqual(question["key"], "crash_shape")
        self.assertIn("performance", {opt["value"] for opt in question["options"]})
        answer = {"crash_shape": "performance"}
        routed = plan(None, None, answer, False)
        self.assertEqual((routed["branch"], routed["branch_source"]), ("performance", "answer"))
        self.assertIn("performance_pattern", {q["key"] for q in routed["questions"]})
        self.assertEqual(plan("app_hang", None, answer, False)["branch"], "app_hang")

    def test_scene_corrections_exclude_the_retracted_scene_and_symptom(self):
        for hint, expected, scene in (
            ("不是换装，是拍照时掉帧", "performance", "photo"),
            ("不是在家园闪退，而是在拍照时卡顿", "performance", "photo"),
            ("没在家园里，是进副本闪退", "crash_scene", "dungeon"),
            ("不是拍照而是传送时卡住", "loading_stall", "teleport"),
            ("家园不卡，进副本才掉帧", "performance", "dungeon"),
            ("换装时不是闪退，是卡顿", "performance", "wardrobe"),
            ("拍照很顺畅，切换地图后卡住了", "loading_stall", "teleport"),
            ("不是换装，是拍照时掉帧，电脑突然重启", "performance", "photo"),
        ):
            with self.subTest(hint=hint):
                data = plan(None, hint, {}, False)
                self.assertEqual((data["branch"], data["scenario"]), (expected, scene))
                self.assertEqual(data["system_stop"], "电脑突然重启" in hint)
        explicit = plan(None, "不是换装，是拍照时掉帧", {}, False, "home")
        self.assertEqual(explicit["scenario"], "home")

    def test_routes_by_outcome_and_scene(self):
        for hint, branch, scene in (
            ("换装时直接闪退", "crash_scene", "wardrobe"), ("衣柜染色后卡顿，没闪退", "performance", "wardrobe"),
            ("一拍照就闪退", "crash_scene", "photo"), ("拍照没崩，但在加载中卡住了", "loading_stall", "photo"),
            ("家园里摆家具时无响应", "app_hang", "home"), ("点进限时活动就闪退", "crash_scene", "event"),
            ("副本每隔几秒卡一下", "performance", "dungeon"), ("特定地图跑动时掉帧", "performance", "map"),
            ("大世界跑图掉帧，没闪退", "performance", "world"), ("传送到新地图很卡但没退出", "performance", "teleport"),
            ("传送加载卡住了", "loading_stall", "teleport"), ("跑图先掉帧又闪退", "crash_in_play", "world"),
            ("Low FPS in Photo Mode, no crash", "performance", "photo"), ("传送完成，一切正常", "unknown", "teleport"),
            ("不是卡顿，是换装时退回桌面", "crash_scene", "wardrobe"), ("游戏没掉帧也没闪退", "unknown", "unknown"),
            ("掉帧但没有黑屏，随后恢复", "performance", "unknown"), ("没闪退，只是换装的时候帧率低", "performance", "wardrobe"),
            ("家园持续卡顿，一直能操作，没有未响应", "performance", "home"),
        ):
            with self.subTest(hint=hint):
                info = plan(None, hint, {}, False)
                self.assertEqual((info["branch"], info["scenario"]), (branch, scene))
                self.assertLessEqual(len(info["questions"]), 2)
        self.assertEqual(validate_symptom("performance"), "performance")
        self.assertTrue(plan(None, "家园掉帧，电脑自动重启", {}, False)["system_stop"])
        self.assertEqual(plan(None, "闪退", {}, False, "wardrobe")["branch"], "crash_scene")
        self.assertEqual(plan(None, "并没有闪退", {}, False, "wardrobe")["branch"], "unknown")

    def test_old_crash_cannot_turn_a_stutter_into_cleanup(self):
        report = prepare_delivery({
            "triage": plan(None, "拍照时帧时间波动", {}, False),
            "redaction": {"applied": True},
            "crash_evidence": {"incident_records": [{"game": True, "kind": "ue_log",
                "time_utc": "2026-12-18T09:10:00Z", "matched_rule_ids": ["shader_compile_failure"]}]}})
        self.assertIn("卡顿", report["analysis"]["cause"])
        self.assertIsNone(report["analysis"]["incident_at"])
        self.assertIn("景深", str(report["repair_plan"]["manual"]))
        self.assertNotIn("cache_clean", str(report["repair_plan"]))
        self.assertEqual(report["analysis"]["rule_ids"], [])

    def test_missing_scene_evidence_only_asks_for_context(self):
        for hint, cue in (("换装时闪退", "衣柜"), ("点进限时活动闪退", "活动阶段"), ("拍照时闪退", "快门"),
                          ("传送后闪退", "目的地"), ("家园摆放家具就闪退", "家具")):
            with self.subTest(hint=hint):
                report = prepare_delivery({"triage": plan(None, hint, {}, False),
                    "redaction": {"applied": True}, "crash_evidence": {}})
                self.assertEqual(report["repair_plan"]["agent"], [])
                self.assertIn(cue, str(report["repair_plan"]["manual"]))
                self.assertEqual(report["analysis"]["status"], "insufficient")
                self.assertNotIn("清理", str(report["repair_plan"]["manual"]))
