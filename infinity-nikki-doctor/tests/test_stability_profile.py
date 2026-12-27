"""Hardware history and player observations must remain separate from diagnoses."""
import json
import unittest
from unittest.mock import patch

from scripts.report_decision import prepare_delivery
from test_v07_delivery import run_cli


class StabilityProfileTests(unittest.TestCase):
    def test_configured_clock_is_not_a_profile(self):
        blocks = {"physical_memory": [{"Speed": 6000, "ConfiguredClockSpeed": 5400, "SerialNumber": "secret-serial"},
                                      {"Speed": 6000, "ConfiguredClockSpeed": 5400}]}
        rc, raw = run_cli("--symptom", "performance", collect_raw_cim={"ok": True, "blocks": blocks})
        self.assertEqual(rc, 0)
        self.assertNotIn("secret-serial", raw)
        report = json.loads(raw)
        self.assertEqual(report["system"]["memory_configuration"], {"modules": 2, "speeds": [6000], "configured": [5400]})
        self.assertNotIn("xmp", report["analysis"]["scope"].get("stability_checks", []))
        confirmed = prepare_delivery(report, observations={"stability": ["xmp", "undervolt", "power"]})
        self.assertIn("5400", str(confirmed["analysis"]["basis"]))
        self.assertIn("XMP", str(confirmed["repair_plan"]["manual"]))

    def test_memory_result_is_not_a_component_diagnosis(self):
        data = {"ok": True, "events": [], "memory_result": {"id": 1202, "level": 2, "at": "2026-12-17T00:00:00Z",
                                                              "message": "secret-event"}}
        rc, raw = run_cli("--symptom", "app_hang", collect_crash_events=data)
        self.assertEqual(rc, 0)
        self.assertNotIn("secret-event", raw)
        report = json.loads(raw)
        self.assertEqual(report["stability_history"]["memory"]["status"], "error")
        self.assertIn("内存诊断", str(report["analysis"]["basis"]))
        self.assertNotIn("硬件损坏", report["analysis"]["cause"])
        self.assertEqual(report["repair_plan"]["manual"][0]["id"], "check_stability")

    def test_stability_cli_and_cut_off(self):
        self.assertEqual(run_cli("--stability", "unknown")[0], 2)
        with patch("scripts.run_diagnosis.collect_live") as live:
            rc, raw = run_cli("--symptom", "performance", "--stability", "power_loss,expo", "--monitor-seconds", "5")
            self.assertEqual(rc, 0)
            live.assert_not_called()
            self.assertEqual(json.loads(raw)["repair_plan"]["manual"][0]["id"], "system_support")
            self.assertFalse(json.loads(raw)["repair_plan"]["agent"])

    def test_windows_history_omits_event_messages_and_splits_severity(self):
        data = {"ok": True, "events": [
            {"ProviderName": "Microsoft-Windows-WHEA-Logger", "Id": key, "TimeCreated": "2026-12-17T00:00:00Z"}
            for key in [17, 17, 46]]}
        report = json.loads(run_cli("--symptom", "performance", collect_crash_events=data)[1])
        self.assertEqual(report["stability_history"]["whea"], {"corrected": 2, "severe": 1})
        self.assertFalse(report["repair_plan"]["agent"])

    def test_unreadable_hardware_log_has_no_invented_zero_count(self):
        data = {"ok": True, "events": [], "whea_available": False}
        report = json.loads(run_cli("--symptom", "performance", "--stability", "xmp", collect_crash_events=data)[1])
        self.assertIsNone(report["stability_history"]["whea"])
        self.assertIn("WHEA", str(report["analysis"]["limitations"]))

    def test_reformatting_or_adding_context_cannot_clear_a_power_loss_stop(self):
        report = json.loads(run_cli("--symptom", "performance", "--stability", "power_loss")[1])
        reviewed = prepare_delivery(report, observations={"software": {"obs": "enabled"}},
                                    capabilities={"diagnostics": True, "sensor_read": True}, monitor_source="ohm")
        self.assertTrue(reviewed["analysis"]["scope"]["system_stop"])
        self.assertFalse(reviewed["repair_plan"]["agent"])
        self.assertNotIn("knowledge", reviewed)
