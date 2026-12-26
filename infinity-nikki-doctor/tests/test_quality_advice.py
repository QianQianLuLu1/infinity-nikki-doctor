"""Separate graphics consultation and incident-specific graphics advice."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.collect_game_config import inspect_quality_settings
from scripts.quality_advice import quality_delivery
from scripts.report_decision import prepare_delivery
from scripts.report_html_report import render_html_report
from scripts.report_markdown_report import render_markdown_report
from scripts.run_diagnosis import build_parser, run_diagnostic
from scripts.validate import ValidationError

HW = {"gpus": [{"Name": "NVIDIA GeForce RTX 3060", "AdapterRAM": 4294967295}],
      "cpu": [{"Name": "Ryzen 5 5600", "NumberOfCores": 6}],
      "computer_system": [{"TotalPhysicalMemory": 16 * 1024 ** 3}]}


class QualityTests(unittest.TestCase):
    def test_three_distinct_goals_without_changing_tier(self):
        choices = []
        for goal in ("visuals", "balanced", "流畅优先"):
            data = quality_delivery(goal, hardware=HW, resolution="1920x1080", vram_mb=12288, target_fps=60)
            self.assertEqual(data["quality_budget"]["official_tier"], "ultra")
            choices.append(sum(data["quality_advice"]["settings"].values()))
            self.assertEqual(data["repair_plan"]["agent"], [])
            self.assertEqual(data["repair_plan"]["approval_prompt"], "")
            for text in (render_html_report(data), render_markdown_report(data)):
                self.assertIn("贴图质量", text)
                for term in ("执行 A1", "闪退原因", "崩溃证据", "提出假设", "AppHang", "当前证据和可用权限"):
                    self.assertNotIn(term, text)
            with self.assertRaises(ValueError):
                prepare_delivery(data)
        self.assertGreater(choices[0], choices[1])
        self.assertGreater(choices[1], choices[2])

    def test_missing_capacity_and_encoded_config(self):
        data = quality_delivery("balanced", hardware=HW, settings={"status": "private_encoded", "values": {"sg.TextureQuality": "3"}})
        self.assertIsNone(data["quality_budget"]["vram_mb"])
        self.assertEqual(data["quality_budget"]["current_levels"], {})
        self.assertIn("_XYP_", str(data["analysis"]))
        self.assertNotIn("4096", str(data["analysis"]))
        self.assertIn("显卡型号", str(quality_delivery("smooth")["analysis"]["limitations"]))

    def test_preferences_and_settings(self):
        data = quality_delivery("visuals", hardware=HW, target_fps=120, vram_mb=4096,
                                settings={"values": {"ResolutionSizeX": 3840, "ResolutionSizeY": 2160,
                                                     "FrameRateLimit": 30, "sg.TextureQuality": 3, "SecretKey": "Hidden"}})
        self.assertEqual(data["input"]["resolution"], [3840, 2160])
        self.assertEqual(data["quality_advice"]["settings"]["sg.TextureQuality"], 1)
        self.assertIn("30 FPS", str(data["analysis"]["basis"]))
        self.assertNotIn("Hidden", str(data))
        self.assertIn("极致 → 中", str(data["repair_plan"]))

    def test_only_the_selected_config_is_read(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "X6Game" / "Saved" / "Config" / "Windows"
            folder.mkdir(parents=True)
            (folder / "GameUserSettings.ini").write_text("[ScalabilityGroups]\nsg.TextureQuality=2\nOther=private\n")
            (folder / "Engine.ini").write_text("Secret=Private")
            settings = inspect_quality_settings(tmp)
            self.assertEqual(settings["values"], {"sg.TextureQuality": "2"})

    def test_cli_avoids_diagnostic_collectors(self):
        with patch("scripts.run_diagnosis.collect_quality_hardware", return_value=HW), \
             patch("scripts.run_diagnosis.inspect_quality_settings", return_value={}), \
             patch("scripts.run_diagnosis.collect_raw_cim", side_effect=AssertionError()) as cim, \
             patch("scripts.run_diagnosis.collect_crash_events") as events, \
             patch("scripts.run_diagnosis.scan_shader_caches") as cache:
            args = build_parser().parse_args(["--quality-goal", "balanced", "--resolution", "1920x1080", "--target-fps", "60"])
            data = run_diagnostic(args)
            self.assertEqual(data["mode"], "quality")
            for key in ("crash_evidence", "triage", "system_policy", "processes", "shader_caches"):
                self.assertNotIn(key, data)
            for mock in (cim, events, cache):
                mock.assert_not_called()

    def test_rejects_invalid_options(self):
        for opts in (["--quality-goal", "smooth", "--deep"], ["--quality-goal", "smooth", "--target-fps", "0"],
                     ["--resolution", "1920x1080"], ["--quality-goal", "visuals", "--resolution", "secret"],
                     ["--quality-goal", "default"]):
            with self.assertRaises(ValidationError):
                run_diagnostic(build_parser().parse_args(opts))

    def test_single_incident_trial_even_with_two_signals(self):
        at = "2026-12-22T20:00:00Z"
        sample = {"captured_at_utc": at, "local_used_mb": 9000, "local_budget_mb": 8000}
        record = {"kind": "ue_log", "time_utc": at, "log_id": 1,
                  "matched_rule_ids": ["raytracing_error_signature", "dxgi_device_hung"]}
        for reply, kind in (("untested", "ray_tracing"), ("still", "texture"), ("fixed", None)):
            data = prepare_delivery({"redaction": {"applied": True}, "quality_budget": {"expected_peak_mb": 13},
                         "triage": {"answers": {"rt_toggle": reply}}, "device_card": {"tier": {"adjustments": ["old"]}},
                         "crash_evidence": {"incident_records": [record], "ue_sessions": [{"log_id": 1, "budget_samples": [sample]}]}})
            self.assertEqual(data["analysis"]["scope"]["graphics_trial"], kind)
            options = data["device_card"]["tier"]["stability_candidates"]
            actions = [i for i in data["repair_plan"]["manual"] if i["id"] == "quality_tier_adjust"]
            self.assertEqual([o["title"] for o in options], [i["title"] for i in actions])
            self.assertEqual(len(actions), int(kind is not None))
            self.assertIsNone(data["quality_budget"]["expected_peak_mb"])
            if kind:
                self.assertIn("光线追踪" if kind == "ray_tracing" else "贴图质量", data["analysis"]["direction"])
