"""Offline feedback is a new observation. It cannot start a probe or revive approvals."""
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timezone
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import run_diagnosis as cli
from scripts.diagnosis_summary import build_summary
from scripts.report_decision import retest_from_summary
from scripts.report_html_report import render_html_report
from scripts.retest_ui import CSS, JS, report_editor
from scripts.validate import ValidationError
from test_diagnosis_summary import case


class RetestFeedbackTests(unittest.TestCase):
    def setUp(self):
        self.baseline = build_summary(case(21))
        clock = patch("scripts.report_decision.datetime")
        clock.start().now.return_value = datetime(2026, 12, 23, 13, tzinfo=timezone.utc)
        self.addCleanup(clock.stop)
        self.test = {"scenario": "teleport", "test_at": "2026-12-22T19:00:00+08:00",
                     "outcome": "no_recurrence", "changes": ["overlay_off"], "minutes": 20,
                     "runs": 1, "game_version": "3.0.1", "same_scene": True}

    def test_feedback_requires_later_record_and_completed_window(self):
        for extra in ({"test_at": "2026-12-21T16:00:00Z"}, {"test_at": "2026-12-23T12:59:00Z"},
                      {"test_at": "2026-12-25T00:00:00Z"}, {"outcome": "not_tested"},
                      {"test_at": None}, {"test_at": "2026-12-22T09:00:00"}, {"minutes": 0}):
            with self.subTest(extra=extra), self.assertRaises(ValidationError):
                retest_from_summary(self.baseline, test={**self.test, **extra})
        for old in (dict(self.baseline, system_stop=True), dict(self.baseline, agent=["A1"])):
            with self.assertRaises(ValidationError):
                retest_from_summary(old, test=self.test)
        update = retest_from_summary(self.baseline, test=dict(self.test, outcome="inconclusive"))
        self.assertIn("还不明确", update["analysis"]["cause"])
        self.assertFalse(update["repair_plan"]["agent"])
        stop = retest_from_summary(self.baseline, test=self.test, observations={"stability": ["power_loss"]})
        self.assertTrue(stop["analysis"]["scope"]["system_stop"])
        self.assertNotIn("暂未复现", stop["analysis"]["cause"])
        self.assertFalse(report_editor(stop, "zh-CN"))

    def test_legacy_versions_remain_inert(self):
        for n in (1, 2, 3):
            old = dict(self.baseline, schema_version=f"diagnosis_summary.v{n}")
            if n < 3:
                old.pop("repair")
            if n == 1:
                old.pop("history")
                old.pop("performance")
            result = retest_from_summary(old, test=self.test)
            latest = build_summary(result)
            self.assertEqual(latest["schema_version"], "diagnosis_summary.v3")
            self.assertEqual(len(latest["history"]), 1)
            self.assertEqual(latest["test"]["changes"], ["overlay_off"])
            for key in ("checks", "signals", "repair", "monitor", "incident_at"):
                self.assertFalse(latest[key])

    def test_cli_reads_only_one_selected_baseline_and_can_save_separately(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(cli, "collect_raw_cim", side_effect=AssertionError) as probe, \
             patch.object(cli, "discover_game_path", side_effect=AssertionError) as discover, \
             patch.object(cli, "collect_log_sources", side_effect=AssertionError) as logs:
            before, after = (Path(tmp) / name for name in ("earlier.json", "later.json"))
            before.write_text(json.dumps(self.baseline), encoding="utf8")
            args = ["--feedback-for", str(before), "--scenario", "photo", "--different-scene",
                    "--test-at", self.test["test_at"], "--test-minutes", "20", "--test-runs", "1",
                    "--test-result", "no_recurrence", "--changes", "overlay_off,texture_down"]
            def run(*extra):
                out, err = StringIO(), StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    code = cli.main(["--no-history", *args, *extra])
                return code, out.getvalue(), err.getvalue()
            status, output, err = run("--format", "json")
            self.assertEqual(status, 0, err)
            data = json.loads(output)
            self.assertEqual(data["mode"], "feedback")
            self.assertFalse(data["repair_plan"]["agent"])
            self.assertIs(data["test_info"]["same_scene"], False)
            self.assertNotIn("earlier.json", output)
            self.assertIn("多项", str(data["comparison"]["limitations"]))
            self.assertEqual(list(Path(tmp).iterdir()), [before])
            status, page, err = run("--format", "html", "--lang", "en", "--summary-out", str(after))
            self.assertEqual(status, 0, err)
            self.assertIn("Player feedback only", page)
            self.assertEqual(len(json.loads(after.read_text("utf8"))["history"]), 1)
            for extra in (["--summary-out", str(before)], ["--monitor-seconds", "2"], ["--deep"], ["--no-redact"],
                          ["--compare-with", str(before)], ["--force"], ["--same-scene"], ["--game-path", tmp],
                          ["--emit-actions"], ["--monitor-file", "fake.csv"], ["--test-result", "not_tested"]):
                self.assertEqual(run(*extra)[0], 2, extra)
            self.assertEqual(json.loads(before.read_text("utf8")), self.baseline)
            for fn in (probe, discover, logs):
                fn.assert_not_called()

    def test_report_and_guide_share_the_same_offline_form(self):
        guide = (Path(__file__).resolve().parents[1]/"assets"/"guide.html").read_text("utf8")
        eligible = case(21)
        page = render_html_report(eligible)
        for html in (page, guide):
            self.assertIn(JS.strip(), html)
            self.assertIn(CSS.strip(), html)
        self.assertEqual(page.count('id="retest-editor"'), 1)
        for key in ("system_stop", "fatal_hardware_error"):
            eligibility = case(21)
            eligibility["analysis"]["scope"][key] = True
            self.assertFalse(report_editor(eligibility, "en"))
        for purpose in ("cache_restore", "cache_clean", "windows_repair", "quality"):
            self.assertFalse(report_editor(dict(eligible, repair_plan={"purpose": purpose}), "en"))
        self.assertFalse(report_editor(dict(eligible, redaction={"applied": False}), "en"))
        self.assertFalse(report_editor(dict(eligible, analysis={"incident_choices": []}), "en"))
