"""Scoped update reviews. All machine and installation data comes from test inputs."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import run_diagnosis as cli
from scripts import health_history as history
from scripts.report_markdown_report import render_markdown_report
from scripts.report_html_report import render_html_report
from scripts.validate import ValidationError
from test_quality_trials import HW

HARDWARE = {**HW, "os": [{"Caption": "Microsoft Windows 11 Pro", "BuildNumber": "26100"}]}
SNAPSHOT = Path(__file__).with_name("official_snapshot_verified.json")


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        for ctx in (patch.dict(os.environ, LOCALAPPDATA=temp.name),
                    patch.object(cli, "collect_raw_cim", side_effect=AssertionError),
                    patch.object(cli, "collect_log_sources", side_effect=AssertionError),
                    patch.object(cli, "collect_crash_events", side_effect=AssertionError),
                    patch.object(cli, "collect_quality_hardware", return_value=HARDWARE),
                    patch.object(cli, "inspect_quality_settings", return_value={"status": "private_encoded"}),
                    patch("scripts.quality_advice.datetime", wraps=datetime)):
            ctx.start()
            self.addCleanup(ctx.stop)
        from scripts.quality_advice import datetime as fixed
        self.clock = fixed
        history_clock = patch("scripts.health_history.datetime", wraps=datetime)
        history_clock.start().now.return_value = datetime(2026, 12, 30, tzinfo=timezone.utc)
        self.addCleanup(history_clock.stop)
        self.clock.now.return_value = datetime(2026, 12, 28, tzinfo=timezone.utc)

    def run_cli(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main([*args, "--format", "json"])
        self.assertEqual(code, 0, err.getvalue()[-400:])
        return json.loads(out.getvalue())

    def test_no_version_guess_no_scan_no_authority_no_history(self):
        result = self.run_cli("--update-check", "--official-snapshot", str(SNAPSHOT), "--region", "cn")
        self.assertEqual(result["mode"], "update_check")
        self.assertIsNone(result["test_info"]["game_version"])
        self.assertNotIn("repair_plan", result)
        self.assertEqual(result["device"]["driver_version"], "32.0.15.7602")
        self.assertEqual(result["checkup"]["items"]["version"]["state"], "unknown")
        self.assertEqual(result["checkup"]["items"]["announcements"]["state"], "unknown")
        self.assertEqual(result["checkup"]["items"]["graphics"]["state"], "unknown")
        self.assertIn("游戏内", result["checkup"]["items"]["graphics"]["detail"])
        self.assertEqual(result["checkup"]["items"]["history"]["state"], "unknown")
        self.assertEqual(list(self.home.iterdir()), [])
        for text in (render_html_report(result), render_markdown_report(result)):
            self.assertIn("游戏更新体检", text)
            self.assertNotIn("执行 A1", text)
            self.assertNotIn("0x887A", text)
        for extra in (["--symptom", "launch_fail"], ["--monitor-seconds", "2"], ["--no-redact"], ["--deep"]):
            with self.assertRaises(ValidationError):
                cli.run_diagnostic(cli.build_parser().parse_args(["--update-check", *extra]))

    def test_check_freshness_exact_region_and_explicit_hardware_problem(self):
        def review(*extra, lang="zh-CN"):
            return self.run_cli("--update-check", "--official-snapshot", str(SNAPSHOT), "--lang", lang, *extra)["checkup"]
        current = review("--game-version", "3.0", "--region", "cn")
        self.assertEqual(current["items"]["hardware"]["state"], "ok")
        self.assertEqual(current["items"]["announcements"]["state"], "ok")
        self.assertIn("1183", str(current["sources"]))
        self.assertIn("3.0", current["items"]["version"]["detail"])
        other = review("--game-version", "3.0", "--region", "global")
        self.assertEqual(other["items"]["announcements"]["state"], "unknown")
        self.assertNotIn("1183", str(other["sources"]))
        with patch.object(cli, "collect_quality_hardware", return_value=dict(HARDWARE,
                  computer_system=[{"TotalPhysicalMemory": 8 * 1024**3}])):
            low = review("--game-version", "3.0", lang="en")
            self.assertEqual(low["items"]["hardware"]["state"], "issue")
            self.assertIn("8 GB", low["items"]["hardware"]["detail"])
            self.assertEqual(review("--game-version", "4.0")["items"]["hardware"]["state"], "unknown")
        self.clock.now.return_value = datetime(2027, 3, 2, tzinfo=timezone.utc)
        stale = review("--game-version", "3.0", "--region", "cn")
        self.assertEqual(stale["items"]["announcements"]["state"], "unknown")
        self.assertEqual(stale["items"]["hardware"]["state"], "unknown")
        self.assertNotIn("1183", str(stale["sources"]))

    def test_driver_conditions_require_unique_model_and_reviewed_version(self):
        card = {"Name": "NVIDIA GeForce RTX 5080", "DriverVersion": "32.0.15.7602"}
        def driver(cards):
            with patch.object(cli, "collect_quality_hardware", return_value=dict(HARDWARE, gpus=cards)):
                return self.run_cli("--update-check", "--game-version", "3.0")["checkup"]
        match = driver([card])
        self.assertEqual(match["items"]["driver"]["state"], "attention")
        self.assertIn("576.02", match["items"]["driver"]["detail"])
        self.assertIn("nvidia.com", str(match["sources"]))
        for cards in ([card, card], [dict(card, Name="RTX 3060")], [dict(card, DriverVersion="32.0.15.9999")]):
            check = driver(cards)
            self.assertEqual(check["items"]["driver"]["state"], "unknown")
            self.assertNotIn("nvidia.com", str(check["sources"]))
        self.clock.now.return_value = datetime(2027, 6, 1, tzinfo=timezone.utc)
        self.assertEqual(driver([card])["items"]["driver"]["state"], "unknown")

    def test_explicit_and_automatic_check_use_confirmed_history_without_repetition(self):
        history.enable()
        first = {"values": {"sg.ShadowQuality": "3", "sg.ViewDistanceQuality": "2"}}
        second = {"values": {"sg.ShadowQuality": "1", "sg.ViewDistanceQuality": "2", "Other": "id"}}
        with patch.object(cli, "inspect_quality_settings", return_value=first):
            self.run_cli("--update-check", "--game-version", "2.9", "--region", "cn")
        self.assertEqual(history.show()["entries"][0]["kind"], "update")
        self.clock.now.return_value = datetime(2026, 12, 29, tzinfo=timezone.utc)
        with patch.object(cli, "inspect_quality_settings", return_value=second):
            options = ["--quality-goal", "balanced", "--game-version", "3.0"]
            self.assertNotIn("checkup", self.run_cli(*options, "--no-history"))
            review = self.run_cli(*options)
            self.assertEqual(review["mode"], "quality")
            check = review["checkup"]
            self.assertEqual(check["trigger"], "version_change")
            self.assertEqual(check["items"]["graphics"]["state"], "attention")
            self.assertIn("2.9", check["items"]["version"]["detail"])
            self.assertNotIn("Other", str(check))
            self.assertIn("阴影质量", render_html_report(review))
            self.assertNotIn("checkup", self.run_cli(*options))
            self.assertNotIn("checkup", self.run_cli("--quality-goal", "balanced", "--game-version", "3.0.1"))
            forced = self.run_cli("--update-check", "--game-version", "3.0", "--region", "cn")
            self.assertEqual(forced["checkup"]["items"]["graphics"]["state"], "attention")
            history.pause()
            self.assertNotIn("checkup", self.run_cli("--quality-goal", "balanced", "--game-version", "4.0"))

    def test_previous_results_only_with_same_source_scene_device_and_driver(self):
        from test_diagnosis_summary import case
        history.enable()
        def observation(day, version, fps, source):
            row = case(day, scenario="world")
            row["test_info"]["game_version"] = version
            row["system"]["total_ram_gb"] = 16
            row["gpu"]["adapters"][0]["driver_version"] = "32.0.15.7602"
            row["performance_goal"] = {"target_fps": 60, "resolution": [1920, 1080]}
            at = row["analysis"]["incident_at"]
            row["analysis"]["scope"]["trace_offsets"] = [10]
            row["monitoring"] = [{"source": source, "start_utc": f"2026-12-{day}T15:09:50Z", "duration_s": 12,
                                  "window": {"at_utc": at, "before": {"metrics": {"fps": {"avg": fps}}}}}]
            self.assertEqual(history.record(row), "saved")
        observation(21, "2.9", 60, "table")
        observation(22, "3.0", 45, "table")
        def check():
            return self.run_cli("--update-check", "--game-version", "3.0")["checkup"]
        review = check()
        self.assertEqual(review["items"]["history"]["state"], "attention")
        self.assertIn("60 → 45 FPS", review["items"]["history"]["detail"])
        observation(23, "3.0", 55, "heybox")
        self.assertEqual(check()["items"]["history"]["state"], "unknown")
        with patch.object(cli, "collect_quality_hardware", return_value=dict(HARDWARE, gpus=[{"Name": "RTX 2060"}])):
            self.assertEqual(check()["items"]["history"]["state"], "unknown")

    def test_next_visit_links_to_each_attached_review_and_retains_manual_step(self):
        history.enable()
        self.run_cli("--update-check", "--game-version", "2.9")
        self.clock.now.return_value = datetime(2026, 12, 29, tzinfo=timezone.utc)
        data = self.run_cli("--quality-goal", "balanced", "--game-version", "3.0")
        html = render_html_report(data)
        first = html.split('id="agent-plan"', 1)[0]
        for key in ("checkup", "adjustments"):
            self.assertTrue(f'href="#{key}"' in first, key)
            self.assertEqual(html.count(f'id="{key}"'), 1)
        self.assertIn("2.9 → 3.0", first)
        self.assertFalse(data["repair_plan"]["agent"])

    def test_history_keeps_six_states_without_saving_publication_text(self):
        history.enable()
        self.run_cli("--update-check", "--game-version", "3.0", "--region", "cn",
                     "--official-snapshot", str(SNAPSHOT))
        first = history.show()["entries"][0]
        self.assertEqual(len(first["review"]), 6)
        self.assertEqual(first["review"]["announcements"], "ok")
        self.assertNotIn("https:", str(first))
        self.assertNotIn("detail", str(first))
        self.clock.now.return_value = datetime(2026, 12, 29, tzinfo=timezone.utc)
        self.run_cli("--quality-goal", "stable", "--game-version", "3.1")
        view = history.show()
        self.assertEqual(view["entries"][-1]["review"]["version"], "attention")
        self.assertIn("历次更新体检", render_markdown_report(view))
        self.assertIn("Update checks over time", render_html_report(history.show(lang="en")))

    def test_check_identifies_the_first_thing_to_verify_and_avoids_misleading_driver_claims(self):
        report = self.run_cli("--update-check")
        self.assertIn("驱动版本", report["checkup"]["items"]["driver"]["detail"])
        self.assertIn("先确认已安装的游戏版本", render_markdown_report(report))
        self.assertNotIn("驱动正常", render_markdown_report(report))
        history.enable()
        self.run_cli("--update-check", "--game-version", "2.9")
        self.clock.now.return_value = datetime(2026, 12, 29, tzinfo=timezone.utc)
        report = self.run_cli("--quality-goal", "balanced", "--game-version", "3.0")
        self.assertIn("已确认版本变化", render_html_report(report))

    def test_missing_official_data_does_not_block_a_host_diagnosis(self):
        from scripts.update_check import review_delivery
        from test_diagnosis_summary import case
        prior, current = case(21), case(22)
        prior["test_info"]["game_version"] = "2.9"
        current["mode"] = "M2_READ_ONLY"
        current.pop("official_verification", None)
        result = review_delivery(current, [history.health_entry(prior)])
        self.assertEqual(result["checkup"]["items"]["hardware"]["state"], "unknown")
        self.assertEqual(result["checkup"]["items"]["announcements"]["state"], "unknown")
        self.assertEqual(result["repair_plan"], current["repair_plan"])
        self.assertNotIn("checkup", current)

    def test_crash_adapter_cannot_select_an_installed_gpu_for_an_update_review(self):
        from scripts.update_check import update_delivery
        from test_diagnosis_summary import case
        current = case(22)
        current["mode"] = "M2_READ_ONLY"
        current["official_verification"] = {}
        current["gpu"]["adapters"].append({"name": "NVIDIA GeForce RTX 5080", "gpu_kind": "discrete",
                                           "driver_version": "32.0.15.7602"})
        logged = {"name": "NVIDIA GeForce RTX 5080"}
        current["crash_evidence"]["adapter_runtime_info"] = logged
        current["analysis"]["scope"] = {"adapter_runtime_info": logged}
        result = update_delivery(current)
        self.assertIsNone(result["device"]["gpu"])
        self.assertIsNone(result["device"]["driver_version"])
        self.assertEqual(result["checkup"]["items"]["driver"]["state"], "unknown")
        self.assertNotIn("nvidia.com", str(result["checkup"]["sources"]))
        self.assertIsNone(history.health_entry(current)["device"]["gpu"])
