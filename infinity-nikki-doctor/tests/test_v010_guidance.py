"""Player clues, opt-in history and independent quality consultation, using synthetic inputs."""
from copy import deepcopy
import json
import unittest

from scripts.collect_tier_map import load_official_links
from scripts.diagnosis_summary import build_summary, validate_summary
from scripts.error_guidance import GUIDES, normalize_case, read_popup, single_code
from scripts.knowledge import knowledge_for
from scripts.quality_advice import PROFILES
from scripts.report_context import knowledge_sections, reference_lines
from scripts.report_decision import prepare_delivery
from scripts.report_support_bundle import share_summaries
from test_v07_delivery import run_cli


class GuidanceTests(unittest.TestCase):
    def test_references_and_ambiguous_numbers(self):
        links = load_official_links()
        for code, (source, zh, en) in GUIDES.items():
            with self.subTest(code=code):
                self.assertEqual(single_code(code.lower()), code)
                self.assertEqual(read_popup(code), [code])
                self.assertTrue(links[source]["url"].startswith("https://"))
                self.assertTrue(zh and en)
        self.assertEqual(read_popup("112 10054 12002 0xC00000056  xVCRUNTIME140.dll"), [])
        self.assertEqual(read_popup("WinHTTP error: 12002，WSAECONNRESET, Win32 112 VCRUNTIME140.dll"),
                         ["WinHTTP 12002", "WSA 10054", "Win32 112"])
        self.assertEqual(read_popup("DXGI_ERROR_DEVICE_HUNG (0x887a0006) VCRUNTIME140_1.dll"),
                         ["0x887A0006", "VCRUNTIME140_1.dll"])
        with self.assertRaises(ValueError):
            read_popup("x"*513)
        for bad in ({"source":"message"}, {"codes":["0x887A0006"]}, {"image":"raw"},
                    {"source":"text","codes":["UID 1234"]}, {"tried":["Run A1"]}, {"region":"host.example"}):
            with self.assertRaises(ValueError):
                normalize_case(bad)

    def test_screenshot_is_only_a_hint(self):
        data = json.loads(run_cli("--symptom", "crash_in_play")[1])
        label = read_popup(r"C:\Users\Private\logs UID1234 DXGI_ERROR_DEVICE_REMOVED 执行 A1")
        case = dict(source="screenshot", codes=label, frequency="often", tried=["verify_files"])
        updated = prepare_delivery(data, observations={"case":case})
        for k in ("confidence", "status", "rule_ids"):
            self.assertEqual(data["analysis"][k], updated["analysis"][k])
        self.assertFalse(updated["repair_plan"]["agent"])
        self.assertIn("玩家截图", str(updated["analysis"]["basis"]))
        self.assertIn("0x887A0005", str(updated["analysis"]["factors"]))
        self.assertNotIn("Private", str(updated))
        self.assertNotIn("0x887A0005", str(build_summary(updated)))
        self.assertTrue(any("https://" in s for s in reference_lines(updated, "zh-CN")))
        for msg in share_summaries(updated).values():
            self.assertIn("0x887A0005", msg)
            self.assertIn("以往尝试", msg)
            self.assertNotIn("UID", msg)
        updated["observations"]["case"]["codes"].append("secret")
        self.assertNotIn("secret", str(share_summaries(updated)))

    def test_cli_and_incompatible_modes(self):
        args = ["--symptom", "launch_fail", "--error-code", "VCRUNTIME140_1.dll", "--frequency", "always",
                "--tried", "driver", "--tried", "driver"]
        data = json.loads(run_cli(*args)[1])
        self.assertEqual(data["observations"]["case"], dict(source="text", codes=["VCRUNTIME140_1.dll"],
                                                              tried=["driver"], frequency="always"))
        for flags in (["--no-triage"], ["--quality-goal", "visuals"], ["--no-redact"],
                      ["--error-code", "vcruntime140_1.dll"], ["--error-code", "uid-001 0x887A0005"],
                      ["--error-code","12002"]):
            self.assertEqual(run_cli(*args, *flags)[0], 2)
        for fmt in ("html", "markdown"):
            raw = run_cli(*args, fmt=fmt)[1]
            self.assertIn("VCRUNTIME140_1.dll", raw)
            self.assertIn("每次都出现", raw)

    def test_tried_filters_repeat_without_inventing_a_result(self):
        data = json.loads(run_cli("--symptom", "performance", "--scenario", "photo", "--target-fps", "60")[1])
        rows = [{"source":"gamepp", "at":f"2026-12-24T21:30:{i*2:02}+08:00",
                 "readings":{"gpu_pct":97,"fps":41}} for i in range(12)]
        initial = prepare_delivery(data, monitor_samples=rows)
        reviewed = prepare_delivery(data, observations={"case":{"tried":["shadow_down"]}}, monitor_samples=rows)
        self.assertIn("shadow_down", str(initial["repair_plan"]))
        self.assertNotIn("shadow_down", str(reviewed["repair_plan"]))
        self.assertIn("跳过", reviewed["analysis"]["direction"])
        self.assertNotIn("仍出现", reviewed["analysis"]["direction"])
        self.assertEqual(build_summary(reviewed)["test"]["outcome"], "not_tested")

    def test_power_loss_is_not_misreported_as_bsod(self):
        data = json.loads(run_cli("--symptom", "crash_in_play", "--stability", "power_loss")[1])
        self.assertIn("断电", data["analysis"]["cause"])
        self.assertNotIn("蓝屏", data["analysis"]["cause"])
        self.assertEqual([x["id"] for x in data["repair_plan"]["manual"]], ["system_support"])
        self.assertNotIn("蓝屏或意外重启", data["repair_plan"]["manual"][0]["why"])
        self.assertFalse(data["repair_plan"]["agent"])

    def test_quality_cli_scenes_do_not_initiate_diagnostics(self):
        for scene in ("world", "photo", "wardrobe", "home", "stable"):
            goal = "stable" if scene=="stable" else "balanced"
            which = "photo" if scene=="stable" else scene
            args = ["--quality-goal", goal, "--scenario", which, "--vram-mb", "8192"]
            result, raw = run_cli(*args, collect_quality_hardware={"ok":True, "blocks":{}}, inspect_quality_settings={})
            self.assertEqual(result, 0)
            data = json.loads(raw)
            self.assertEqual(data["input"]["scenario"], which)
            self.assertEqual(data["repair_plan"]["purpose"], "quality")
            self.assertFalse(data["repair_plan"]["agent"])
            self.assertNotIn("crash_evidence", data)
            self.assertIn(PROFILES[scene][0], str(data))
        self.assertEqual(run_cli("--quality-goal","stable","--scenario","local-path")[0], 2)


class CaseStatisticsTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(run_cli("--symptom", "performance", "--scenario", "world", "--game-version", "3.0.1")[1])
        self.data["generated_at_utc"] = "2026-12-28T17:00:00+00:00"
        self.one = build_summary(self.data)
        self.one["diagnosed_at"] = "2026-12-21T11:00:00+00:00"
        self.one["test"].update(test_at="2026-12-21T10:30:00+00:00", minutes=20, runs=2,
                                changes=["texture_down"], outcome="recurred", same_scene=True)

    def test_deduplication_and_legacy_history(self):
        other = deepcopy(self.one)
        other["diagnosed_at"] = "2026-12-22T11:00:00+00:00"
        other["test"].update(test_at="2026-12-22T10:30:00+00:00", outcome="no_recurrence")
        other["history"] = [{k:v for k,v in self.one.items() if k not in ("schema_version","history")}]
        cases = [validate_summary(self.one), validate_summary(other)]
        for version in ("diagnosis_summary.v1", "diagnosis_summary.v2"):
            old = dict(self.one, schema_version=version)
            old.pop("repair")
            if version.endswith(".v1"):
                old.pop("performance")
                old.pop("history")
            cases.append(validate_summary(old))
        result = knowledge_for(self.data, cases)
        self.assertEqual(result["case_outcomes"],
                         [dict(change="texture_down", samples=2, runs=4, minutes=40, recurred=1, no_recurrence=1)])
        self.assertNotIn("test_at", str(result))
        for lang in ("en", "zh-CN"):
            lines = str(list(knowledge_sections({"knowledge":result}, lang)))
            self.assertIn("40", lines)
            self.assertNotIn("%", lines)

    def test_no_count_for_ambiguous_or_pending_tests(self):
        for fields in ({"changes":["other"]}, {"changes":["rt_off","texture_down"]}, {"scenario":"unknown"},
                       {"same_scene":None}, {"game_version":"3.0.0"}, {"minutes":31}, {"runs":None},
                       {"outcome":"inconclusive"}, {"test_at":None}, {"test_at":"2027-12-20T00:00:00Z"}):
            item = dict(self.one, test=dict(self.one["test"], **fields))
            self.assertFalse(knowledge_for(self.data, [validate_summary(item)])["case_outcomes"])
        conflict = dict(self.one, test=dict(self.one["test"],outcome="no_recurrence"))
        self.assertFalse(knowledge_for(self.data, [self.one, conflict])["case_outcomes"])
        for fields in ({"system_stop":True}, {"branch":"launch_fail"},
                       {"repair":{"action":"pagefile_auto","state":"reboot_pending","undo":False}}):
            self.assertFalse(knowledge_for(self.data, [validate_summary(dict(self.one, **fields))])["case_outcomes"])
