"""One diagnostic snapshot can be narrowed to a player-confirmed event."""
import copy
import unittest

from scripts.report_decision import prepare_delivery
from scripts.report_html_report import render_html_report
from scripts.report_markdown_report import render_markdown_report


def snapshot():
    def event(at, rule, **kwargs):
        return {"time_utc": at, "matched_rule_ids": [rule], "kind": "ue_log", "game": True, **kwargs}
    return {"schema_version": "m2.v1", "lang": "zh-CN", "input": {"choose_incident": True},
            "redaction": {"applied": True}, "generated_at_utc": "2026-12-25T02:10:00Z",
            "triage": {"branch": "crash_in_play"}, "crash_evidence": {"incident_records": [
                event("2026-12-24T10:00:00+08:00", "out_of_memory_explicit", log_id=1),
                event("2026-12-24T02:00:01Z", "out_of_memory_explicit", kind="wer"),
                event("2026-12-24T02:00:33Z", "dxgi_device_removed", log_id=2),
                event("2026-12-24T10:00:00Z", "shader_compile_failure", time_estimated=True),
                event("2026-12-25T01:00:00Z", "display_driver_timeout_4101", kind="event_log", game=False),
                event("2026-12-26T01:00:00Z", "application_hang"),
                event("2026-11-26T01:00:00Z", "application_hang")]}}


class IncidentSelectionTests(unittest.TestCase):
    def test_choose_from_deduplicated_dates_without_guessing_or_inheriting_actions(self):
        report = prepare_delivery(snapshot())
        choices = report["analysis"]["incident_choices"]
        self.assertEqual(len(choices), 2)
        self.assertIn("图形设备", choices[0]["label"])
        self.assertIn("内存", choices[1]["label"])
        self.assertIsNone(report["analysis"]["incident_at"])
        self.assertEqual(report["analysis"]["rule_ids"], [])
        self.assertFalse(report["repair_plan"]["agent"] or report["repair_plan"]["manual"])
        for doc in (render_html_report(report), render_markdown_report(report)):
            self.assertIn("都不是", doc)
            self.assertIn(choices[1]["local_time"], doc)
        original = copy.deepcopy(report)
        chosen = prepare_delivery(report, incident_choice=2)
        self.assertEqual(chosen["analysis"]["rule_ids"], ["out_of_memory_explicit"])
        self.assertNotIn("incident_choices", chosen["analysis"])
        self.assertEqual(original, report)
        for invalid in (True, 3, -1):
            with self.assertRaises(ValueError):
                prepare_delivery(report, incident_choice=invalid)
        self.assertFalse(prepare_delivery(report, incident_choice=0)["analysis"]["rule_ids"])

    def test_no_dates_and_hardware_stop_do_not_produce_spurious_choices(self):
        report = snapshot()
        report["crash_evidence"] = {}
        result = prepare_delivery(report)
        self.assertEqual(result["analysis"]["incident_choices"], [])
        self.assertIn("没有", result["analysis"]["cause"])
        report["input"]["system_stop"] = True
        result = prepare_delivery(report)
        self.assertNotIn("incident_choices", result["analysis"])
        self.assertEqual(result["repair_plan"]["manual"][0]["id"], "system_support")
