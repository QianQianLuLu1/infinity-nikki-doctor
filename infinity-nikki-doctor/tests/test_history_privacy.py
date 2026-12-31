"""History boundaries using synthetic reports, a temporary profile and no system probes."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import health_history as history, run_diagnosis as cli
from scripts.diagnosis_summary import build_summary
from scripts.repair_session import RepairSession
from scripts.update_check import review_delivery
from scripts.validate import ValidationError
from test_recurrence_delivery import diagnosis


def legacy_entry(day, fps):
    """Fixed v0.12 shape, independent of the current archive writer."""
    return dict(kind="diagnosis", region=None, branch="crash_in_play", system_stop=False,
                diagnosed_at=day + "T16:00:00+00:00", incident_at=day + "T15:10:00+00:00",
                device=dict(cpu="RYZEN5-5600", gpu="RTX3060", driver_version="32.0.15.1234",
                            ram_gb=32, os_build="26100"),
                test=dict(scenario="home", game_version="3.0", test_at=None, minutes=None, runs=None,
                          outcome="not_tested", changes=[], same_scene=None),
                performance=dict(target_fps=60, resolution=[1920, 1080], display_fps=fps),
                checks=[], signals=[], readings=[], settings={}, monitor={}, budget={}, repair={})


class HistoryPrivacyTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, LOCALAPPDATA=folder.name)
        env.start()
        self.addCleanup(env.stop)
        self.db = Path(folder.name) / "NikkiDoctor" / "HealthHistory" / "history.json"
        clock = patch.object(history, "datetime", wraps=datetime)
        self.now = clock.start().now
        self.addCleanup(clock.stop)
        self.now.return_value = datetime(2026, 12, 30, 12, tzinfo=timezone.utc)

    def store(self, *rows):
        self.db.parent.mkdir(parents=True, exist_ok=True)
        data = dict(schema="health_history.v1", state="active", entries=rows)
        raw = json.dumps(data, indent=2).encode("utf-8")
        self.db.write_bytes(raw)
        return raw

    def diagnose(self, day, *extra):
        out, err = StringIO(), StringIO()
        with patch.object(cli, "run_diagnostic", return_value=diagnosis(day)), \
                redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["--format", "json", *extra])
        self.assertEqual(code, 0, err.getvalue())
        return json.loads(out.getvalue()), err.getvalue()

    def test_legacy_measurements_and_events_aggregate_without_rewriting_retained_records(self):
        self.now.return_value = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
        rows = [legacy_entry("2026-11-20", 45), legacy_entry("2026-12-10", 55)]
        original = self.store(*rows)
        view = history.show(days=30)
        self.assertEqual(view["entries"], rows)
        note, = view["recurrence"]
        self.assertEqual((note["type"], note["count"]), ("crash", 2))
        line, = view["trends"]["series"]
        self.assertEqual(line["metric"], "display_fps")
        self.assertEqual([(p["month"], p["median"]) for p in line["points"]],
                         [("2026-11", 45), ("2026-12", 55)])
        self.assertEqual(self.db.read_bytes(), original)

    def test_skipping_a_visit_never_opens_the_archive_or_increments_the_next_count(self):
        original = self.store(legacy_entry("2026-12-20", 45))
        with patch.object(history, "private_folder", side_effect=AssertionError) as access:
            skipped, _ = self.diagnose(21, "--no-history")
            access.assert_not_called()
        self.assertNotIn("recurrence", skipped)
        self.assertEqual(self.db.read_bytes(), original)
        reviewed, _ = self.diagnose(22)
        note, = reviewed["recurrence"]
        self.assertEqual(note["count"], 2)
        self.assertNotIn("2026-12-21", str(note))
        self.assertEqual(history.show()["recurrence"], [note])
        for key in ("recurrence", "trends", "private_name", "Secret"):
            self.assertNotIn(key, self.db.read_text(encoding="utf-8"))

    def test_paused_and_cleared_visits_do_not_inherit_history_in_diagnosis(self):
        self.store(legacy_entry("2026-12-19", 45), legacy_entry("2026-12-20", 50))
        history.pause()
        paused = self.db.read_bytes()
        report, _ = self.diagnose(21)
        self.assertNotIn("recurrence", report)
        self.assertEqual(self.db.read_bytes(), paused)
        self.assertEqual(history.show()["recurrence"][0]["count"], 2)
        history.clear(confirmation=history.clear()["confirm_token"])
        history.resume()
        empty = history.show()
        self.assertEqual(empty["trends"], {"months": [], "series": []})
        self.assertEqual(empty["recurrence"], [])
        report, _ = self.diagnose(22)
        self.assertNotIn("recurrence", report)
        self.assertEqual(history.show()["crash_count"], 1)

    def test_untrusted_derived_fields_in_the_store_are_never_displayed_or_overwritten(self):
        row = legacy_entry("2026-12-20", 45)
        raw = self.store(dict(row, recurrence=[dict(type="crash", count=99, scenario="private-marker")]))
        with self.assertRaises(ValidationError):
            history.show()
        report, warning = self.diagnose(21)
        self.assertNotIn("recurrence", report)
        self.assertNotIn("private-marker", json.dumps(report) + warning)
        self.assertIn("健康档案", warning)
        self.assertEqual(self.db.read_bytes(), raw)

    def test_repair_preview_progress_and_result_do_not_inherit_recurrence_dates(self):
        previous = legacy_entry("2026-12-19", 45)
        reviewed = review_delivery(diagnosis(22), [previous])
        self.assertIn(previous["incident_at"], reviewed["recurrence"][0]["dates"])
        facts = dict(verify_requested=True, space_checked=True, channel="steam")
        session = RepairSession(reviewed, "verify_client", facts=facts, use_history=False)
        preview = session.report
        pid = preview["repair_plan"]["plan_id"]
        session.begin_assisted("执行 A1", current_plan_id=pid)
        running = session.report
        result = session.finish_assisted(current_plan_id=pid, observed={"cancelled": True})
        self.assertEqual(result["repair_outcome"]["state"], "cancelled")
        for public in (preview, running, result, build_summary(result)):
            self.assertNotIn("recurrence", public)
            self.assertNotIn(previous["incident_at"], json.dumps(public))
        self.assertFalse(self.db.exists())

    def test_366_day_view_still_obeys_calendar_year_retention_including_leap_day(self):
        for year, day in ((2027, 28), (2028, 29)):
            with self.subTest(year=year):
                self.now.return_value = datetime(year, 2, day, 12, tzinfo=timezone.utc)
                cutoff = datetime(year - 1, 2, 28, 12, tzinfo=timezone.utc)
                row = legacy_entry(cutoff.date().isoformat(), 45)
                kept = dict(row, diagnosed_at=cutoff.isoformat(), incident_at=cutoff.isoformat())
                expired = (cutoff - timedelta(seconds=1)).isoformat()
                self.store(dict(row, diagnosed_at=expired, incident_at=expired), kept)
                view = history.show(days=366)
                self.assertEqual(view["entries"], [kept])
                self.assertEqual(view["crash_count"], 1)
                self.assertEqual(json.loads(self.db.read_bytes())["entries"], [kept])
