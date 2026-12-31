"""Player-facing history operations. No calls use a real profile directory."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import health_history as history
from scripts.validate import ValidationError


class HistoryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        env = patch.dict(os.environ, LOCALAPPDATA=folder.name)
        env.start()
        self.addCleanup(env.stop)
        self.clock = patch.object(history, "datetime", wraps=datetime)
        self.clock_mock = self.clock.start()
        self.addCleanup(self.clock.stop)
        self.now = datetime(2026, 12, 30, 12, tzinfo=timezone.utc)
        self.clock_mock.now.return_value = self.now

    def test_player_must_opt_in_and_can_pause_resume(self):
        self.assertEqual(history.status()["state"], "off")
        self.assertFalse(list(self.home.iterdir()))
        with self.assertRaises(ValidationError):
            history.resume()
        self.assertFalse(list(self.home.iterdir()))
        self.assertEqual(history.enable()["state"], "active")
        self.assertEqual(history.pause()["state"], "paused")
        self.assertEqual(history.status()["state"], "paused")
        self.assertEqual(history.resume()["state"], "active")
        self.assertEqual(history.status()["count"], 0)

    def test_deduplicate_reports_and_count_an_incident_once_without_free_text(self):
        from test_diagnosis_summary import case
        item = case(21, changes=("shadow_down",))
        now = self.now
        item["generated_at_utc"] = (now - timedelta(minutes=3)).isoformat()
        item["analysis"]["incident_at"] = (now - timedelta(minutes=10)).isoformat()
        item["game_config"] = {"user_settings": {"values": {"sg.ShadowQuality": "2", "secret": "Hidden"}}}
        self.assertEqual(history.record(item), "off")
        self.assertFalse(list(self.home.iterdir()))
        history.enable()
        self.assertEqual(history.record(item), "saved")
        self.assertEqual(history.record(item), "duplicate")
        self.assertEqual(history.record(dict(item, generated_at_utc=now.isoformat())), "saved")
        view = history.show(days=30)
        self.assertEqual(view["count"], 2)
        self.assertEqual(view["crash_count"], 1)
        self.assertEqual(view["entries"][0]["settings"], {"sg.ShadowQuality": "2"})
        self.assertEqual(view["entries"][0]["test"]["changes"], ["shadow_down"])
        self.assertEqual(view["entries"][0]["device"]["gpu"], "RTX3060")
        for bad in ("Hidden", "private_name", "Secret", "repair_plan", "prior_rounds", "excerpt", "CLEAN-"):
            self.assertNotIn(bad, json.dumps(view))
        history.pause()
        self.assertEqual(history.record(item), "paused")
        self.assertEqual(history.show()["count"], 2)
        history.resume()
        self.assertEqual(history.record(dict(item, redaction={"applied": False})), "skipped")
        self.assertEqual(history.record(dict(item, analysis={"incident_choices": []})), "skipped")
        self.assertEqual(history.status()["count"], 2)

    def test_clear_preview_expires_when_data_changes_and_keeps_other_stores(self):
        from test_diagnosis_summary import case
        history.enable()
        for folder in ("QualityProfiles", "Recovery"):
            sibling = self.home / "NikkiDoctor" / folder
            sibling.mkdir()
            (sibling / "private.json").write_text("keep")
        history.record(case(20))
        preview = history.clear()
        self.assertEqual((preview["status"], preview["count"]), ("preview", 1))
        history.record(case(21))
        with self.assertRaises(ValidationError):
            history.clear(confirmation=preview["confirm_token"])
        self.assertEqual(history.show()["count"], 2)
        confirmed = history.clear(confirmation=history.clear()["confirm_token"])
        self.assertEqual((confirmed["status"], confirmed["state"]), ("cleared", "active"))
        self.assertEqual(history.status()["count"], 0)
        for path in self.home.rglob("private.json"):
            self.assertEqual(path.read_text(), "keep")
        self.assertEqual(len(list(self.home.rglob("private.json"))), 2)

    def test_rolling_year_keeps_exact_boundary_and_discards_older_observations(self):
        from test_diagnosis_summary import case
        history.enable()
        history.record(case(20))
        history.record(case(21))
        self.clock_mock.now.return_value = datetime(2027, 12, 21, 16, tzinfo=timezone.utc)
        self.assertEqual(history.show()["count"], 1)
        self.assertEqual(history.status()["count"], 1)
        self.assertEqual(history.record(case(20)), "skipped")
        item = dict(case(21), generated_at_utc="2028-01-01T01:23:00Z")
        self.assertEqual(history.record(item), "skipped")
        self.assertEqual(history.show()["count"], 1)

    def test_months_preserve_gaps_and_use_incident_and_retest_dates(self):
        from test_diagnosis_summary import case
        history.enable()
        first = case(21)
        first["analysis"]["incident_at"] = "2026-10-20T10:00:00Z"
        first["test_info"]["test_at"] = "2026-10-20T09:57:00Z"
        history.record(first)
        history.record(dict(first, generated_at_utc="2026-12-22T16:00:00Z"))
        history.record(case(23))
        view = history.show(days=85)
        self.assertEqual(view["crash_count"], 2)
        months = view["trends"]["months"]
        self.assertEqual([m["month"] for m in months], ["2026-10", "2026-11", "2026-12"])
        self.assertEqual([m["partial"] for m in months], [True, False, True])
        self.assertEqual([m["crashes"] for m in months], [1, None, 1])
        self.assertEqual([m["entries"] for m in months], [0, 0, 3])
        self.assertEqual(months[0]["retests"], {"recurred": 1, "no_recurrence": 0, "inconclusive": 0})
        self.assertIsNone(months[1]["retests"])
        self.assertEqual(history.show(days=30)["crash_count"], 1)
        self.assertEqual(history.show(days=1)["trends"]["months"], [])

    def test_recurring_symptoms_respect_the_requested_period_and_stay_out_of_the_archive(self):
        from test_diagnosis_summary import case
        history.enable()
        history.record(case(21))
        history.record(case(28))
        history.record(dict(case(28), generated_at_utc="2026-12-29T16:00:00Z"))
        view = history.show()
        note, = view["recurrence"]
        self.assertEqual((note["type"], note["count"], note["scene_count"], note["days"]), ("crash", 2, 2, 30))
        self.assertFalse(history.show(days=3).get("recurrence"))
        self.assertNotIn("recurrence", str(view["entries"]))
        self.assertNotIn("trends", str(view["entries"]))
        history.pause()
        self.assertEqual(history.show()["recurrence"], [note])
        self.assertEqual(history.active_entries(), [])

    def test_automatic_and_profile_counts_share_the_same_utc_second_at_the_30_day_boundary(self):
        from scripts.diagnosis_summary import test_info
        from scripts.update_check import review_delivery
        from test_diagnosis_summary import case
        history.enable()
        self.clock_mock.now.return_value = self.now.replace(microsecond=825000)
        for days in (30, 0):
            stamp = (self.now - timedelta(days=days)).isoformat()
            report = dict(case(21), mode="M2_READ_ONLY", generated_at_utc=stamp, test_info=test_info(scenario="home"))
            report["analysis"]["incident_at"] = stamp
            delivered = review_delivery(report, history.active_entries())
            self.assertEqual(history.record(delivered), "saved")
        self.assertEqual(delivered["recurrence"][0]["count"], 2)
        selected = history.show(days=30)
        self.assertEqual(selected["crash_count"], 2)
        self.assertEqual(selected["recurrence"], delivered["recurrence"])
        self.clock_mock.now.return_value = self.now + timedelta(seconds=1)
        self.assertFalse(history.show()["recurrence"])

    def test_recurrence_is_readable_in_both_views_and_markdown_without_authority(self):
        from scripts.report_html_report import render_html_report
        from scripts.report_markdown_report import render_markdown_report
        from test_diagnosis_summary import case
        history.enable()
        history.record(case(21, scenario="home"))
        history.record(case(22, scenario="home"))
        for lang, label, scene in (("zh-CN", "近 30 天记录到 2 次闪退", "家园"),
                                   ("en", "2 crashes recorded in 30 days", "Home")):
            view = history.show(lang=lang)
            page = render_html_report(view)
            self.assertEqual(page.count(label), 2)
            for text in (page, render_markdown_report(view)):
                self.assertIn(label, text)
                self.assertIn(scene, text)
                self.assertNotIn("执行 A1", text)
                self.assertNotIn("Run A1", text)
                self.assertNotIn("confirmation_prompt", text)

    def test_diagnosing_an_unrelated_old_crash_does_not_create_another_current_incident(self):
        from scripts.diagnosis_summary import test_info
        from scripts.update_check import review_delivery
        from test_diagnosis_summary import case
        history.enable()
        old = case(20)
        old["analysis"]["status"] = "historical"
        old["analysis"]["scope"]["historical"] = True
        old["test_info"] = test_info(scenario="home")
        history.record(old)
        current = dict(case(21), mode="M2_READ_ONLY", test_info=test_info(scenario="home"))
        self.assertNotIn("recurrence", review_delivery(current, history.active_entries()))
        history.record(current)
        view = history.show()
        self.assertEqual((view["count"], view["crash_count"]), (2, 1))
        self.assertFalse(view["recurrence"])

    def test_local_monthly_charts_have_tabular_alternatives_and_accept_older_views(self):
        from scripts.report_html_report import render_html_report
        from scripts.report_markdown_report import render_markdown_report
        from test_diagnosis_summary import case
        history.enable()
        history.record(case(21))
        view = history.show(days=60)
        html = render_html_report(view)
        text = render_markdown_report(view)
        for metric in ("crashes", "retests"):
            self.assertEqual(html.count(f'data-metric="{metric}"'), 2)
        for title in ("月度闪退记录", "月度复测结果"):
            self.assertIn(title, text)
            self.assertLess(html.index(title), html.index("最近记录"))
        self.assertNotIn("<svg", text)
        self.assertIn("2026-12", text)
        legacy = {k: v for k, v in view.items() if k not in ("trends", "recurrence")}
        self.assertIn("最近记录", render_html_report(legacy))
        self.assertNotIn('data-metric="crashes"', render_html_report(legacy))

    def test_performance_history_groups_measured_means_and_keeps_unknown_conditions_in_timeline(self):
        from scripts.diagnosis_summary import test_info
        from test_diagnosis_summary import case
        history.enable()
        for n, (stamp, fps) in enumerate([("2026-10-12", 41), ("2026-10-13", 53),
                                         ("2026-11-15", 55), ("2026-12-13", 62)]):
            data = case(21)
            data["test_info"] = test_info(scenario="home", game_version="3.0")
            data["performance_goal"] = dict(target_fps=60, resolution=[1920, 1080])
            data["generated_at_utc"] = stamp + "T15:15:00Z"
            at = stamp + "T15:10:00Z"
            data["analysis"]["incident_at"] = at
            data["analysis"]["scope"]["trace_offsets"] = [30]
            data["monitoring"] = [dict(source="table", start_utc=stamp + "T15:09:30Z", duration_s=30,
                                       window=dict(at_utc=at, before=dict(metrics={"fps": {"avg": fps}})))]
            if n == 2:
                data["performance_goal"].pop("target_fps")
            self.assertEqual(history.record(data), "saved")
        view = history.show()
        self.assertEqual(len(view["entries"]), 4)
        series, = view["trends"]["series"]
        self.assertEqual(series["metric"], "sample_fps")
        self.assertEqual(series["points"], [{"month": "2026-10", "median": 47, "count": 2},
                                            {"month": "2026-12", "median": 62, "count": 1}])

    def test_history_commands_bilingual_timeline_and_restricted_outputs(self):
        from contextlib import redirect_stdout, redirect_stderr
        from io import StringIO
        from test_diagnosis_summary import case
        def run(*args):
            out, err = StringIO(), StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = history.main(list(args))
            return code, out.getvalue(), err.getvalue()
        self.assertEqual(run("enable")[0], 0)
        history.record(case(21, changes=("shadow_down",)))
        for lang, label in (("zh-CN", "健康档案"), ("en", "Health history")):
            for fmt in ("markdown", "html"):
                code, text, err = run("show", "--days", "30", "--lang", lang, "--format", fmt)
                self.assertEqual(code, 0, err)
                self.assertIn(label, text)
                self.assertIn("RTX3060", text)
                self.assertIn("3.0.1", text)
                self.assertNotIn("Secret", text)
                self.assertNotIn("执行 A1", text)
                self.assertNotIn('class="plan-item"', text)
        self.assertEqual(json.loads(run("show")[1])["crash_count"], 1)
        self.assertEqual(run("show", "--days", "0")[0], 2)
        self.assertEqual(run("pause", "--output", "bad.json")[0], 2)
        self.assertEqual(history.status()["state"], "active")
        self.assertEqual(run("clear")[0], 0)
        self.assertEqual(history.status()["count"], 1)

    def test_cli_records_only_completed_feedback_and_survives_bad_or_linked_state(self):
        from contextlib import redirect_stdout, redirect_stderr
        from io import StringIO
        from test_diagnosis_summary import case
        from scripts.run_diagnosis import main
        from scripts.diagnosis_summary import build_summary
        src = self.home / "first.json"
        src.write_text(json.dumps(build_summary(case(21))), encoding="utf8")
        args = ["--feedback-for", str(src), "--scenario", "home", "--test-at", "2026-12-23T08:00:00Z",
                "--test-minutes", "15", "--test-runs", "2", "--test-result", "no_recurrence", "--format", "json"]
        def run(*extra):
            out, err = StringIO(), StringIO()
            with patch("scripts.report_decision.datetime", wraps=datetime) as dt, redirect_stdout(out), redirect_stderr(err):
                dt.now.return_value = self.now
                code = main([*args, *extra])
            self.assertEqual(code, 0, err.getvalue())
            self.assertEqual(json.loads(out.getvalue())["mode"], "feedback")
            return err.getvalue()
        run()
        self.assertEqual(list(self.home.iterdir()), [src])
        history.enable()
        run("--no-history")
        self.assertEqual(history.status()["count"], 0)
        run()
        self.assertEqual(history.show()["entries"][0]["kind"], "feedback")
        db = self.home / "NikkiDoctor" / "HealthHistory" / "history.json"
        link = self.home / "alias.json"
        os.link(db, link)
        original = db.read_bytes()
        self.assertIn("健康档案", run())
        self.assertEqual(link.read_bytes(), original)
        link.unlink()
        db.write_text('{"state":"active","state":"paused"}')
        self.assertIn("健康档案", run())
        self.assertIn("paused", db.read_text())

    def test_records_bounded_sensor_means_not_points_outside_retest(self):
        from test_diagnosis_summary import case
        history.enable()
        report = case(21)
        report["monitoring"] = [
            {"source": "table", "start_utc": "2026-12-21T15:09:50Z", "duration_s": 12,
             "window": {"at_utc": "2026-12-21T15:10:00Z", "before": {"metrics": {
                "gpu_c": {"avg": 66.5, "points": [[1, 77]]}, "fps": {"avg": 55}}}}},
            {"source": "table", "start_utc": "2026-12-21T16:00:00Z", "duration_s": 15,
             "metrics": {"gpu_c": {"avg": 93}}}]
        self.assertEqual(history.record(report), "saved")
        data = history.show()["entries"][0]
        self.assertEqual(data["readings"], [{"source": "table", "values": {"gpu_c": 66.5, "fps": 55}}])
        self.assertNotIn("points", str(data))

    def test_archive_distinguishes_graphics_advice_from_measured_frames(self):
        from scripts.quality_advice import quality_delivery
        from scripts.quality_trial import compare_quality
        from scripts.report_html_report import render_html_report
        from test_quality_trials import HW
        history.enable()
        settings = {"values": {"sg.TextureQuality": "0", "FrameRateLimit": 60, "ResolutionSizeX": "1920",
                               "ResolutionSizeY": "1080", "secret": "ignore"}}
        advice = quality_delivery("balanced", hardware=HW, settings=settings, target_fps=90, scenario="wardrobe")
        advice["generated_at_utc"] = (self.now - timedelta(minutes=5)).isoformat()
        self.assertEqual(history.record(advice), "saved")
        def measurements(second, fps):
            return [{"source": "game", "readings": {"fps": fps, "gpu_c": 65},
                     "at": f"2026-12-30T09:15:{second+t:02}Z"} for t in range(11)]
        trial = compare_quality(measurements(0, 43), measurements(25, 50), same_scene=True, same_conditions=True,
                                change="reflection", scenario="wardrobe", game_version="3.0")
        trial["generated_at_utc"] = self.now.isoformat()
        self.assertEqual(history.record(trial), "saved")
        view = history.show()
        a, b = view["entries"]
        self.assertEqual([a["kind"], b["kind"]], ["quality", "trial"])
        self.assertEqual(a["settings"]["sg.TextureQuality"], "0")
        self.assertNotIn("sample_fps", a["performance"])
        self.assertNotIn("secret", a["settings"])
        self.assertEqual(b["trial"]["before"]["fps"], 43)
        self.assertEqual(b["trial"]["after"]["fps"], 50)
        html = render_html_report(view)
        self.assertIn("反射质量", html)
        self.assertIn("43 → 50", html)

    def test_selected_archived_observation_reuses_the_existing_feedback_path_without_a_file(self):
        from scripts.report_decision import retest_from_summary
        from test_diagnosis_summary import case
        history.enable()
        history.record(case(21))
        entry = history.show()["entries"][0]
        prior = history.summary_from_entry(entry)
        self.assertEqual(prior["history"], [])
        self.assertFalse(set(prior) & {"settings", "readings", "kind", "region", "repair_plan"})
        feedback = retest_from_summary(prior, test=dict(scenario="home", game_version="3.0.1",
            minutes=10, runs=2, test_at="2026-12-22T12:00:00Z", outcome="no_recurrence"))
        feedback["generated_at_utc"] = self.now.isoformat()
        history.record(feedback)
        self.assertEqual([e["kind"] for e in history.show()["entries"]], ["diagnosis", "feedback"])
        for invalid in (dict(entry, kind="quality"), dict(entry, hint="unexpected")):
            with self.assertRaises(ValidationError):
                history.summary_from_entry(invalid)

    def test_archive_preserves_per_metric_comparability_for_sparse_channels(self):
        from scripts.quality_trial import compare_quality
        from scripts.report_markdown_report import render_markdown_report
        history.enable()
        def series(minute, fps, mb):
            return [dict(source="game", at=f"2026-12-27T12:{minute}:{i:02}Z",
                         readings=dict(vram_mb=mb, **({"fps": fps} if i < 2 else {}))) for i in range(12)]
        report = compare_quality(series(10, 45, 8000), series(15, 90, 7000), same_scene=True, same_conditions=True)
        report["generated_at_utc"] = self.now.isoformat()
        history.record(report)
        timeline = history.show()
        details = timeline["entries"][0]["trial"]
        self.assertEqual(details["compared"], ["vram_mb"])
        table = render_markdown_report(timeline)
        self.assertIn("8000 → 7000", table)
        self.assertNotIn("45 → 90", table)
        self.assertIn("样本", render_markdown_report(report))
