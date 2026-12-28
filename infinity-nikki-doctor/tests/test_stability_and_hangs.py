"""Synthetic Windows records and optional in-chat observations only."""
import unittest

from scripts.collect_processes import match_overlay_processes
from scripts.parse_event_log_parser import parse_crash_events
from scripts.parse_wer_parser import parse_wer_reports
from scripts.report_decision import ensure_decision, prepare_delivery
from scripts.triage_questionnaire import decide_branch, system_incident
from scripts.triage_evidence import build_evidence_flags

AT = "2026-12-24T13:15:00+00:00"


def report(*rules, branch="crash_in_play", apps=()):
    records = [{"kind": "event_log", "matched_rule_ids": [rule], "time_utc": AT,
                "game": not rule.startswith("whea")} for rule in rules]
    return {"redaction": {"applied": True}, "triage": {"branch": branch},
            "processes": match_overlay_processes({"processes": [{"ProcessName": app} for app in apps]}),
            "crash_evidence": {"incident_records": records}, "input": {"incident_at": AT}}


def event(provider, eid, message, **more):
    return {"ProviderName": provider, "Id": eid, "TimeCreated": AT, "Message": message, **more}


def rules_for(*events):
    parsed = parse_crash_events({"ok": True, "events": list(events), "counts": {}})
    return [x["rule_id"] for x in parsed["signatures"]]


class HangTests(unittest.TestCase):
    def test_routing(self):
        for text, branch in (("卡在加载界面", "loading_stall"), ("进图读条一直不动", "loading_stall"),
                             ("进入地图就提示未响应", "app_hang"), ("游戏卡死", "app_hang"),
                             ("登录界面进不去", "launch_fail")):
            self.assertEqual(decide_branch(None, text)[0], branch, text)
        self.assertEqual(decide_branch(None, "卡死", {"hang_outcome": "exit"})[0], "crash_in_play")
        self.assertTrue(system_incident("游戏卡死后电脑自动重启"))
        self.assertFalse(system_incident("没有蓝屏，只有未响应"))

    def test_distinguishes_negations_and_similar_phrases(self):
        for hint in ("电脑没有重启", "游戏自动重启了", "电脑只是卡死，不会重启", "电脑没蓝屏也没自动重启", "电脑是手动重启的",
                     "主机没有断电", "未发生蓝屏", "No BSOD"):
            self.assertFalse(system_incident(hint), hint)
        for hint in ("没有蓝屏，电脑却重启了", "系统自行重启", "主机突然关机", "游戏卡住后意外重启", "电脑自己断电", "PC rebooted"):
            self.assertTrue(system_incident(hint), hint)
        self.assertFalse(system_incident("电脑重启", {"system_stop": "no"}))
        for hint, branch in (("无限暖暖正常加载，掉帧", "performance"), ("无限暖暖无限加载", "loading_stall"),
                             ("下载没问题，登录转圈", "loading_stall"), ("加载一直卡住，没有提示未响应", "loading_stall"),
                             ("无限暖暖加载完闪退", "crash_scene"), ("传送加载时退回了桌面", "crash_scene")):
            self.assertEqual(decide_branch(None, hint)[0], branch, hint)

    def test_1002_and_1001(self):
        for msg in ("程序 X6Game.exe 版本 1.0 停止与 Windows 交互。", "The program X6Game.exe version 1.0 stopped interacting with Windows."):
            self.assertEqual(rules_for(event("Application Hang", 1002, msg)), ["application_hang"])
        self.assertEqual(rules_for(event("Application Hang", 1002, "", HangApp="X6Game.exe")), ["application_hang"])
        self.assertEqual(rules_for(event("Application Hang", 1002, "", HangApp="Other.exe")), [])
        self.assertEqual(rules_for(event("Windows Error Reporting", 1001, "Event Name: AppHangB1\nP1: X6Game.exe\n")), ["application_hang"])

    def test_apphang_in_wer_is_not_a_crash(self):
        parsed = parse_wer_reports({"reports": [{"raw": ("EventType=AppHangB1\nAppName=" + app).encode("utf-8")}
                                                for app in ("Other.exe", "X6Game.exe")]})
        self.assertEqual(parsed["apphang_count"], 1)
        self.assertEqual(parsed["appcrash_count"], 0)
        self.assertEqual([s["rule_id"] for s in parsed["signatures"]], ["application_hang"])
        data = ensure_decision(report("application_hang", branch="app_hang"))
        self.assertEqual(data["analysis"]["status"], "observed")
        self.assertEqual([a["id"] for a in data["repair_plan"]["manual"]], ["record_stall"])

    def test_unrelated_old_crash_never_authorizes_cleanup(self):
        data = report("shader_compile_failure", branch="loading_stall")
        data.pop("input")
        result = ensure_decision(data)
        self.assertEqual(result["repair_plan"]["agent"], [])
        self.assertIn("加载", result["analysis"]["cause"])


class StabilityTests(unittest.TestCase):
    def test_one_whea_level_only(self):
        for eid in (17, 19, 47, 18, 46):
            level = "fatal" if eid in (18, 46) else "corrected"
            msg = "A fatal hardware error has occurred. A corrected hardware error has occurred."
            self.assertEqual(rules_for(event("Microsoft-Windows-WHEA-Logger", eid, msg)), [f"whea_{level}_hardware_error"])

    def test_guidance_and_stop(self):
        data = report("dxgi_device_hung", "whea_corrected_hardware_error")
        plan = prepare_delivery(data)["repair_plan"]
        self.assertTrue(plan["agent"])
        for term in ("XMP", "EXPO", "降压", "供电", "温度", "游戏加加", "小黑盒"):
            self.assertIn(term, str(plan["manual"]))
        for obs in ({"stability": ["bsod"]}, {"stability": ["reboot"]}):
            stopped = prepare_delivery(data, observations=obs)
            self.assertEqual(stopped["repair_plan"]["agent"], [])
            self.assertEqual([a["id"] for a in stopped["repair_plan"]["manual"]], ["system_support"])
            with self.assertRaises(ValueError):
                prepare_delivery(data, observations=obs, review={"basis": ["继续尝试"]})

    def test_monitor_timing_and_private_data(self):
        data = report("dxgi_device_hung")
        monitor = {"source": "gamepp", "at": "2026-12-24T21:15:07+08:00", "readings": {"gpu_c": 80, "gpu_w": 112.5}}
        result = prepare_delivery(data, observations={"monitor": monitor})
        self.assertIn("80 °C", str(result["analysis"]["basis"]))
        self.assertTrue(result["analysis"]["scope"]["monitor_near_incident"])
        self.assertEqual(result["analysis"]["rule_ids"], ["dxgi_device_hung"])
        for at in ({}, {"at": "2026-12-25T13:00:00Z"}):
            result = prepare_delivery(data, observations={"monitor": {"source": "heybox", "readings": {"gpu_c": 72}, **at}})
            self.assertFalse(result["analysis"]["scope"]["monitor_near_incident"])
            self.assertIn("仅供参考", str(result["analysis"]["limitations"]))
            self.assertNotIn("stability_checks", result["analysis"]["scope"])
        for bad in ({"raw": "Private"}, {"at": "2026-12-24T20:30:00"}, {"readings": {"fps": True}},
                    {"readings": {"gpu_c": float("nan")}}, {"readings": {"gpu_pct": 101}}, {"source": "Private"}):
            with self.assertRaises(ValueError):
                prepare_delivery(data, observations={"monitor": {**monitor, **bad}})

    def test_running_process_needs_confirmation_before_a_feature_trial(self):
        data = report("dxgi_device_removed", apps=("GamePP.exe",))
        def check(observations):
            rows = prepare_delivery(data, observations=observations)["repair_plan"]["manual"]
            return next(x for x in rows if x["id"] == "background_apps_close")
        observation = check({})
        self.assertFalse(observation.get("change"))
        self.assertNotIn("暂停", str(observation["steps"]))
        trial = check({"software": {"gamepp": "enabled"}})
        self.assertEqual(trial["change"], "overlay_off")
        self.assertIn("同一场景", trial["verify"][0])
        self.assertIn("恢复", trial["rollback"][0])

    def test_feature_checks(self):
        data = report("dxgi_device_removed", apps=("GamePP.exe", "OBS64", "uu"))
        def checks(feedback):
            result = prepare_delivery(data, observations={"software": feedback})
            return [x for x in result["repair_plan"]["manual"] if x["id"] == "background_apps_close"]
        self.assertIn("正在运行", checks({})[0]["why"])
        self.assertIn("游戏加加", checks({"gamepp": "enabled"})[0]["title"])
        self.assertIn("反复对照", checks({"obs": "confirmed"})[0]["why"])
        self.assertEqual(checks({"obs": "no_effect", "gamepp": "disabled"}), [])
        self.assertNotIn("代理", str(checks({"proxy": "enabled"})))
        net = report("login_init_failure_text", apps=("uu",))
        self.assertFalse(build_evidence_flags(net, set())["overlay_running"])
        self.assertIn("游戏加速器", str(prepare_delivery(net)["repair_plan"]["manual"]))
        self.assertNotIn("游戏加速器", str(checks({})))
        data["gpu_usage"] = {"available": True, "contention_detected": True,
                             "background_consumers": [{"process": "msedge", "utilization": 60}]}
        self.assertIn("单次读数", checks({})[0]["why"])
