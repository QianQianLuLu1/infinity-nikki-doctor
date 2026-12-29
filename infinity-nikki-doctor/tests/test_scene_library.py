"""Only the named version and interaction can match a specific game notice."""
import json
import unittest
from scripts.error_guidance import read_popup, single_code
from scripts.knowledge import knowledge_for, _catalog
from scripts.report_context import knowledge_sections
from scripts.scene_guidance import infer_scene, interaction_codes
from test_v07_delivery import run_cli


class SceneLibrary(unittest.TestCase):
    def test_denied_interaction_is_not_a_pending_question_or_historical_hit(self):
        args = ("--symptom", "crash_scene", "--scenario", "wardrobe", "--game-version", "2.5.1")
        def issues(hint):
            data = json.loads(run_cli(*args, "--symptom-hint", hint)[1])
            return data["knowledge"]["versions"], list(knowledge_sections(data, "zh-CN"))
        self.assertTrue(issues("换装闪退")[0][0]["pending_trigger"])
        self.assertNotIn("pending_trigger", issues("使用推荐搭配闪退")[0][0])
        for hint in ("没有用推荐搭配，换装时闪退", "不是推荐搭配，而是打开衣柜闪退", "没点推荐搭配",
                     "wardrobe crash without recommended outfit"):
            versions, sections = issues(hint)
            self.assertFalse(versions)
            self.assertNotIn("推荐搭配", str(sections))
        self.assertFalse(interaction_codes("星间奇旅收集其他道具"))
        self.assertFalse(interaction_codes("星间奇旅卡住了"))
        self.assertIn("bird_gift", interaction_codes("星间奇旅收集赠礼候鸟交互异常"))

    def test_version_trigger_and_exact_scene_without_private_locations(self):
        for version, hint, branch, scene, issue in (
            ("1.0", "进入停电大抢救关卡闪退", "crash_scene", "dungeon", "official_1_0_blackout_rescue_crash"),
            ("1.0", "采集后拾取奇想星时闪退", "crash_in_play", "world", "official_1_0_wishing_orb_crash"),
            ("2.5", "大喵相机角色模型异常", "unknown", "photo", "official_2_5_model_display_anomaly"),
            ("2.11.1", "订制工坊界面无响应", "app_hang", "wardrobe", "official_2_11_studio"),
            ("2.11", "家园里家具染色无法保存", "unknown", "home", "official_2_11_home_dye"),
            ("2.11", "星间奇旅收集赠礼候鸟交互异常", "unknown", "event", "official_2_11_event"),
            ("2.10", "金鬃逐晓切换捕虫后卡死", "app_hang", "world", "official_2_10_ride_catch"),
        ):
            with self.subTest(scene=scene, hint=hint):
                code, raw = run_cli("--symptom", branch, "--symptom-hint", hint+" 位置Secret123456", "--game-version", version)
                self.assertEqual(code, 0)
                self.assertNotIn("Secret123456", raw)
                data = json.loads(raw)
                self.assertEqual(data["triage"]["scenario"], scene)
                self.assertEqual([r["id"] for r in data["knowledge"]["versions"]], [issue])
                data["triage"]["interactions"] = []
                self.assertFalse(knowledge_for(data)["versions"])
        self.assertEqual(infer_scene("花愿镇一动就退出"), "map")
        self.assertEqual(infer_scene("传送到花愿镇时报错"), "teleport")

    def test_resource_information_does_not_establish_corruption(self):
        for scene in ("home", "photo", "event", "map", "teleport", "wardrobe"):
            data = json.loads(run_cli("--symptom", "loading_stall", "--scenario", scene, "--game-version", "3.0")[1])
            self.assertEqual(data["knowledge"]["versions"][0]["status"], "guidance")
            self.assertNotIn("fixed_in_version", data["knowledge"]["versions"][0])
            self.assertNotIn("verify_client", str(data["repair_plan"]["agent"]))
            self.assertIn("功能说明", str(list(knowledge_sections(data, "zh-CN"))))

    def test_deduplicate_historical_references_and_check_applicability(self):
        for version, expected in [("1.0", "相关版本公告"), ("3.0", "历史关键词参考")]:
            data = json.loads(run_cli("--symptom", "crash_rt", "--symptom-hint", "开光追闪退", "--game-version", version)[1])
            sections = list(knowledge_sections(data, "zh-CN"))
            self.assertIn(expected, str(sections))
            self.assertEqual(str(sections).count("news/109"), 1)
        from scripts.run_diagnosis import load_official_known_issues
        versions = {row["id"]: row for row in _catalog("version_notes")[1]}
        for item in load_official_known_issues():
            if item["issue_id"] in versions:
                self.assertEqual(item.get("trigger"), versions[item["issue_id"]].get("trigger"))
        for row in versions.values():
            if row["status"] == "maintenance":
                self.assertTrue(row["region"] in ("cn", "global"))

    def test_network_and_storage_codes_need_namespaces(self):
        self.assertEqual(read_popup("ERROR_CRC, WinHTTP: 12030 WSAECONNREFUSED"), ["Win32 23", "WinHTTP 12030", "WSA 10061"])
        self.assertEqual(single_code("ERROR_WINHTTP_SECURE_CERT_DATE_INVALID"), "WinHTTP 12037")
        self.assertIsNone(single_code("12175"))
        self.assertFalse(read_popup("3 5 23 32 10051 10053 10065 12037 12175"))
