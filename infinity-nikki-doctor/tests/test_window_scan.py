"""Tests for overlay process/UI-title matching (M3/T2)."""

from __future__ import annotations

import unittest

from scripts.collect_processes import OVERLAY_RULES, match_overlay_processes


def _proc(name: str, pid: int = 100, title: str = "") -> dict:
    return {"ProcessName": name, "Id": pid, "MainWindowTitle": title}


class TestOverlayMatching(unittest.TestCase):
    def test_process_name_hit(self):
        res = match_overlay_processes({"processes": [_proc("rtss.exe")]})
        self.assertEqual([i["key"] for i in res["items"]], ["rtss"])
        self.assertEqual(res["items"][0]["matched_by"], ["process_name"])
        self.assertEqual(res["items"][0]["instance_count"], 1)
        self.assertEqual(res["items"][0]["window_hit_count"], 0)

    def test_title_keyword_hit_with_unexpected_process_name(self):
        res = match_overlay_processes({"processes": [_proc("weird_loader_xyz", title="OBS Studio 30.1 - Scene")]})
        self.assertEqual([i["key"] for i in res["items"]], ["obs"])
        self.assertEqual(res["items"][0]["matched_by"], ["window_title"])
        self.assertEqual(res["items"][0]["instance_count"], 0)
        self.assertEqual(res["items"][0]["window_hit_count"], 1)

    def test_both_methods_merge_without_duplicating_rule(self):
        res = match_overlay_processes({"processes": [_proc("RTSSHooksLoader64.exe", title="RivaTuner Statistics Server")]})
        self.assertEqual(len(res["items"]), 1)
        self.assertEqual(sorted(res["items"][0]["matched_by"]), ["process_name", "window_title"])

    def test_titles_never_returned(self):
        secret = "OBS Studio 30.1 - private-scene-name-xyz"
        res = match_overlay_processes({"processes": [_proc("obs64.exe", title=secret)]})
        blob = repr(res)
        self.assertNotIn("private-scene-name-xyz", blob)
        self.assertNotIn("'MainWindowTitle':", blob)

    def test_anticheat_process_filtered(self):
        res = match_overlay_processes({"processes": [_proc("EasyAntiCheat_EOS.exe", title="RivaTuner OSD")]})
        self.assertEqual(res["items"], [])

    def test_window_scan_summary_counts_titled_rows(self):
        res = match_overlay_processes({"processes": [
            _proc("chrome.exe", 1, "New Tab"),
            _proc("obs64.exe", 2, "OBS Studio"),
        ]})
        scan = res["window_scan"]
        self.assertEqual(scan["status"], "ok")
        self.assertEqual(scan["scanned_window_count"], 2)
        self.assertEqual(scan["matched_window_count"], 1)
        self.assertIn("MainWindowTitle", scan["note"])

    def test_empty_input_keeps_legacy_envelope(self):
        res = match_overlay_processes({})
        for key in ("scanned_process_count", "matched_rule_count", "total_matched_instances", "items", "note", "window_scan"):
            self.assertIn(key, res)
        self.assertEqual(res["items"], [])
        self.assertEqual(res["window_scan"]["status"], "unavailable")

    def test_rules_have_no_window_class_field_and_are_unique(self):
        keys = [r["key"] for r in OVERLAY_RULES]
        self.assertEqual(len(keys), len(set(keys)))
        for rule in OVERLAY_RULES:
            self.assertNotIn("window_classes", rule)
            self.assertTrue(rule["names"])
            self.assertIn("title_keywords", rule)


if __name__ == "__main__":
    unittest.main()