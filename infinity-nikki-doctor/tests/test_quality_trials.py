"""Player-visible tuning priorities and controlled before/after comparisons."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.quality_advice import quality_delivery
from scripts.report_html_report import render_html_report
from scripts.report_markdown_report import render_markdown_report
from scripts import run_diagnosis as cli
from scripts.validate import ValidationError

HW = {"gpus": [{"Name": "NVIDIA GeForce RTX 3060", "DriverVersion": "32.0.15.7602"}],
      "cpu": [{"Name": "Ryzen 5 5600", "NumberOfCores": 6}],
      "computer_system": [{"TotalPhysicalMemory": 16 * 1024 ** 3}]}


class QualityTrialTests(unittest.TestCase):
    def test_order_changes_with_bottleneck_scene_and_settings(self):
        for lang, heading in (("zh-CN", "调整顺序"), ("en", "Adjustment order")):
            for scene, first in (("home", "sg.ShadowQuality"), ("photo", "sg.ViewDistanceQuality"),
                                 ("wardrobe", "sg.ReflectionQuality"), ("world", "sg.ReflectionQuality")):
                result = quality_delivery("balanced", hardware=HW, lang=lang, resolution="2560x1440",
                                          target_fps=60, scenario=scene, vram_mb=12288)
                guidance = result["quality_advice"]["adjustments"]
                self.assertEqual(len({r["key"] for r in guidance}), 8)
                self.assertEqual(guidance[0]["key"], first)
                self.assertTrue(all(row["reason"] and row["restore"] for row in guidance))
                self.assertTrue(all(row["current"] is None for row in guidance))
                for text in (render_html_report(result), render_markdown_report(result)):
                    self.assertIn(heading, text)
                    self.assertIn(guidance[0]["reason"], text)
                self.assertFalse(result["repair_plan"]["agent"])
        low = quality_delivery("balanced", hardware=HW, settings={"values": {"sg.TextureQuality": 3}},
                               scenario="wardrobe", vram_mb=4096)
        self.assertEqual(low["quality_advice"]["adjustments"][0]["key"], "sg.TextureQuality")
        cap = quality_delivery("balanced", hardware=HW, settings={"values": {"FrameRateLimit": "30"}},
                               target_fps=60, scenario="home")
        self.assertEqual(cap["quality_advice"]["adjustments"][0]["key"], "FrameRateLimit")
        self.assertEqual(cap["quality_advice"]["adjustments"][0]["current"], "30 FPS")
        self.assertEqual(cap["quality_advice"]["adjustments"][0]["target"], "60 FPS")

    def test_two_files_only_compare_confirmed_compatible_trials(self):
        with tempfile.TemporaryDirectory() as temp:
            a, b = [Path(temp) / name for name in ("private-before.csv", "private-after.csv")]
            for file, fps, ram in ((a, 40, 6300), (b, 60, 5000)):
                file.write_text("elapsed_s,fps,vram_mb,gpu_pct,gpu_c,gpu_w,frame_ms\n" +
                                "".join(f"{t},{fps},{ram},95,70,120,{1000/fps}\n" for t in range(11)))
            args = ["--quality-compare", str(a), str(b), "--quality-change", "shadow",
                    "--scenario", "world", "--target-fps", "60", "--game-version", "3.0"]
            def run(*extra):
                out, err = StringIO(), StringIO()
                with patch.object(cli, "collect_raw_cim", side_effect=AssertionError), \
                     patch.object(cli, "collect_quality_hardware", side_effect=AssertionError), \
                     redirect_stdout(out), redirect_stderr(err):
                    code = cli.main(["--no-history", *args, "--format", "json", *extra])
                self.assertEqual(code, 0, err.getvalue()[-400:])
                return json.loads(out.getvalue())
            initial = run()
            self.assertFalse(initial["trial"]["comparable"])
            self.assertFalse(initial["trial"]["deltas"])
            for lang, title in (("zh-CN", "画质实测对比"), ("en", "Graphics test comparison")):
                result = run("--same-scene", "--same-conditions", "--lang", lang)
                self.assertEqual(result["mode"], "quality_trial")
                data = result["trial"]
                self.assertTrue(data["comparable"])
                self.assertEqual(data["deltas"]["fps"], 20)
                self.assertEqual(data["deltas"]["vram_mb"], -1300)
                self.assertEqual(data["deltas"]["gpu_w"], 0)
                self.assertTrue(data["reached_target"])
                self.assertNotIn("low_1", data["deltas"])
                self.assertNotIn("private-", str(result))
                for text in (render_html_report(result), render_markdown_report(result)):
                    self.assertIn(title, text)
                    self.assertIn("+20", text)
                    self.assertIn("-1300", text)
                    self.assertNotIn("执行 A1", text)

    def test_single_screenshots_source_mismatch_and_sparse_channels_never_claim_gains(self):
        from scripts.quality_trial import compare_quality
        def points(start, source="game"):
            return [{"at": f"2026-12-24T20:00:{start+t:02}Z", "source": source,
                     "readings": {"gpu_pct": 65, **({"fps": 52} if t < 3 else {})}} for t in range(12)]
        conditions = dict(same_scene=True, same_conditions=True, target_fps=60)
        a, b = points(0), points(20)
        one = {"source": "game", "readings": {"fps": 60}}
        data = compare_quality(one, b[0], **conditions)["trial"]
        self.assertFalse(data["comparable"])
        self.assertIsNone(data["reached_target"])
        self.assertEqual(data["before"]["values"]["fps"], 60)
        for other, reason in ((points(4), "order"), (points(20, "heybox"), "source"), (b[:5], "duration")):
            result = compare_quality(a, other, **conditions)["trial"]
            self.assertFalse(result["deltas"])
            self.assertIn(reason, result["limitations"])
        data = compare_quality(a, b, **conditions)["trial"]
        self.assertEqual(data["deltas"], {"gpu_pct": 0})
        self.assertIsNone(data["reached_target"])
        with self.assertRaises(ValidationError):
            compare_quality([{"source": "game", "readings": {"gpu_w": -10}}], b, **conditions)
        with self.assertRaises(ValidationError):
            compare_quality("one.csv", "one.csv")
        for other in (["--monitor-seconds", "2"], ["--no-redact"], ["--summary-out", "x.json"]):
            with self.assertRaises(ValidationError):
                cli.run_diagnostic(cli.build_parser().parse_args(["--quality-compare", "before.csv", "after.csv", *other]))

    def test_entered_counts_cannot_turn_single_readings_into_timed_observations(self):
        from scripts.quality_trial import compare_quality
        before = {"source": "game", "readings": {"fps": 40, "vram_mb": 6400}}
        after = {"source": "game", "readings": {"fps": 60, "vram_mb": 5000}}
        conditions = dict(same_scene=True, same_conditions=True, target_fps=60)
        trial = compare_quality(before, after, **conditions)["trial"]
        self.assertFalse(trial["comparable"])
        self.assertEqual(trial["deltas"], {})
        self.assertIn("samples", trial["limitations"])
        self.assertIsNone(trial["reached_target"])
        with self.assertRaises(ValidationError):
            compare_quality(dict(before, duration_s=30, samples=31),
                            dict(after, duration_s=30, samples=31), **conditions)

    def test_presentmon_uses_display_intervals_and_separates_frame_generation(self):
        from scripts.quality_trial import compare_quality
        with tempfile.TemporaryDirectory() as temp:
            a, b = (Path(temp) / name for name in ("frames-a.csv", "frames-b.csv"))
            def make(file, ms, kind):
                file.write_text("Application,CPUStartTime,FrameTime,DisplayedTime,FrameType\n" +
                                  "".join(f"X6Game.exe,{i*20},5,{ms},{kind}\n" for i in range(120)))
            make(a, 25, "Application")
            make(b, 20, "Application")
            result = compare_quality(a, b, same_scene=True, same_conditions=True)["trial"]
            self.assertEqual(result["deltas"], {"display_fps": 10, "low_1": 10, "p99_ms": -5})
            make(b, 20, "Generated")
            result = compare_quality(a, b, same_scene=True, same_conditions=True)["trial"]
            self.assertFalse(result["comparable"])
            self.assertIn("source", result["limitations"])

    def test_first_recommendation_and_manual_steps_follow_the_same_order_as_the_table(self):
        advice = quality_delivery("balanced", hardware=HW, scenario="wardrobe",
                                  target_fps=60, settings={"values": {"FrameRateLimit": "30"}})
        rows = advice["quality_advice"]["adjustments"]
        steps = advice["repair_plan"]["manual"][0]["steps"]
        self.assertEqual(len(steps), 8)
        for row, step in zip(rows, steps):
            self.assertIn(row["label"], step)
        self.assertIn(rows[0]["label"], advice["analysis"]["direction"])
        self.assertIn("60 FPS", advice["analysis"]["direction"])
