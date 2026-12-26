"""M4/T2 + T4: background GPU utilization sampling and WHEA hardware-error context."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts import collect_gpu_usage as gpu_usage_mod
from scripts.collect_gpu_usage import collect_gpu_usage, summarize_gpu_usage
from scripts.parse_event_log_parser import is_relevant_event, parse_crash_events, parse_event_message
from scripts.parse_signature_rules import get_rule
from scripts import triage_planner as planner


def _row(pid: int, util: float, engine: int = 0) -> dict:
    return {"Name": f"pid_{pid}_luid_0x00000000_0x0000C4A5_phys_0_eng_{engine}_engtype_3D", "UtilizationPercentage": util}


class TestGpuUsageSummary(unittest.TestCase):
    def test_aggregates_per_process_and_flags_background(self):
        res = summarize_gpu_usage(
            [_row(100, 30.0), _row(100, 10.0, 1), _row(200, 25.0)],
            {100: "X6Game-Win64-Shipping", 200: "chrome"},
        )
        self.assertEqual(res["process_count"], 2)
        self.assertEqual(res["total_utilization"], 65.0)
        game = next(i for i in res["top"] if i["pid"] == 100)
        self.assertTrue(game["is_game"])
        self.assertEqual(game["utilization"], 40.0)
        self.assertTrue(res["contention_detected"])
        self.assertEqual([i["process"] for i in res["background_consumers"]], ["chrome"])

    def test_below_threshold_not_flagged(self):
        res = summarize_gpu_usage([_row(200, 5.0)], {200: "explorer"})
        self.assertFalse(res["contention_detected"])

    def test_malformed_rows_ignored(self):
        res = summarize_gpu_usage([None, {}, {"Name": "garbage"}, _row(1, 0)], {})
        self.assertEqual(res["process_count"], 0)
        self.assertFalse(res["contention_detected"])

    def test_unknown_pid_falls_back_to_pid_label(self):
        res = summarize_gpu_usage([_row(999, 20.0)], {})
        self.assertEqual(res["top"][0]["process"], "pid 999")


class TestGpuUsageCollection(unittest.TestCase):
    def test_collect_parses_rows(self):
        payload = json.dumps({"rows": [_row(100, 20.0)], "error": None})
        with mock.patch.object(gpu_usage_mod, "run_powershell_script", return_value={"ok": True, "stdout": payload}):
            res = collect_gpu_usage({"processes": [{"Id": 100, "ProcessName": "X6Game-Win64-Shipping.exe"}]})
        self.assertTrue(res["available"])
        self.assertFalse(res["contention_detected"])

    def test_collect_handles_script_failure(self):
        with mock.patch.object(gpu_usage_mod, "run_powershell_script", return_value={"ok": False, "error": "超时"}):
            res = collect_gpu_usage({})
        self.assertFalse(res["available"])
        self.assertFalse(res["contention_detected"])

    def test_collect_handles_counter_error(self):
        with mock.patch.object(gpu_usage_mod, "run_powershell_script",
                               return_value={"ok": True, "stdout": json.dumps({"rows": [], "error": "class not found"})}):
            res = collect_gpu_usage({})
        self.assertFalse(res["available"])
        self.assertIn("计数器", res["note"])

    def test_collect_handles_bad_json(self):
        with mock.patch.object(gpu_usage_mod, "run_powershell_script", return_value={"ok": True, "stdout": "not json"}):
            res = collect_gpu_usage({})
        self.assertFalse(res["available"])


class TestWheaEvents(unittest.TestCase):
    def _event(self, eid: int, message: str) -> dict:
        return {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": eid,
            "TimeCreated": "2026-12-20T10:00:00Z",
            "Message": message,
        }

    def test_whea_event_is_kind_whea_and_relevant(self):
        parsed = parse_event_message(self._event(18, "A fatal hardware error has occurred."))
        self.assertEqual(parsed["kind"], "whea")
        self.assertTrue(is_relevant_event(parsed))

    def test_fatal_record_maps_to_fatal_rule(self):
        res = parse_crash_events({"ok": True, "events": [self._event(18, "A fatal hardware error has occurred.")], "counts": {}})
        rule_ids = {s["rule_id"] for s in res["signatures"]}
        self.assertIn("whea_fatal_hardware_error", rule_ids)

    def test_corrected_record_maps_to_corrected_rule(self):
        res = parse_crash_events({"ok": True, "events": [self._event(17, "A corrected hardware error has occurred.")], "counts": {}})
        rule_ids = {s["rule_id"] for s in res["signatures"]}
        self.assertIn("whea_corrected_hardware_error", rule_ids)

    def test_rules_declared_in_system_policy_category(self):
        for rid in ("whea_corrected_hardware_error", "whea_fatal_hardware_error"):
            rule = get_rule(rid)
            self.assertIsNotNone(rule, f"缺少规则 {rid}")
            self.assertEqual(rule["category"], "system_policy")

    def test_whea_signature_feeds_planner_and_dimension(self):
        flags = planner.build_evidence_flags({
            "crash_evidence": {"signatures": [{"rule_id": "whea_fatal_hardware_error"}]},
        })
        self.assertTrue(flags["whea"])

    def test_whea_candidate_is_tactful_and_not_a_purchase_advice(self):
        from scripts.parse_blame_ranker import rank_top_reasons
        snap = {
            "crash_evidence": {
                "evidence_available": True,
                "signatures": [{"rule_id": "whea_fatal_hardware_error", "category": "system_policy",
                                "title": "WHEA", "weight": 40, "total_count": 2,
                                "corroborated": False, "source_types": ["event_log"]}],
                "symptoms_summary": {},
            },
            "system": {}, "storage": {}, "gpu": {}, "processes": {"items": []}, "shader_caches": [],
        }
        items = rank_top_reasons(snap, top_n=5)
        whea = [i for i in items if i["rule_id"] == "whea_hardware_signal"]
        self.assertTrue(whea, "WHEA 记录应生成一条归因项")
        text = " ".join(whea[0]["actions"] + whea[0]["evidence"])
        for banned in ("建议更换硬件", "该换电脑", "显卡太弱", "硬件淘汰"):
            self.assertNotIn(banned, text)
        self.assertEqual(whea[0]["primary_category"], "system_policy")


if __name__ == "__main__":
    unittest.main()