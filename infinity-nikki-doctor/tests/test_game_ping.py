"""Paired player readings are unconnected to website timing."""
import json
import re
from pathlib import Path
import tempfile
import unittest

from scripts.report_decision import prepare_delivery
from scripts.report_html_report import render_html_report
from scripts.report_markdown_report import render_markdown_report


def base(branch="high_latency", at=None):
    return {"schema_version": "m2.v1", "lang": "zh-CN", "redaction": {"applied": True},
            "triage": {"branch": branch}, "input": {"incident_at": at}, "network": {"region": "cn"}}


def samples(ping=140, fps=59):
    return [{"at": f"2026-12-25T10:00:{2*i:02}Z", "source": "game",
             "readings": {"game_ping_ms": 34 if i < 4 else ping, "fps": 60 if i < 4 else fps}}
            for i in range(9)]


class GameTimingTests(unittest.TestCase):
    def test_both_branches_explain_four_patterns_and_plot_matching_times(self):
        for branch in ("performance", "high_latency"):
            for ping, fps, expected in ((140, 59, "network"), (40, 35, "performance"),
                                        (180, 37, "both"), (34, 60, "stable")):
                with self.subTest(branch=branch, expected=expected):
                    report = prepare_delivery(base(branch), monitor_samples=samples(ping, fps))
                    pair = report["analysis"]["scope"]["game_timing"]
                    self.assertEqual(pair["pattern"], expected)
                    self.assertEqual(pair["count"], 9)
                    self.assertIn('class="paired-chart"', render_html_report(report))
                    self.assertIn("游戏延迟", render_markdown_report(report))
                    self.assertNotIn("已确认根因", str(report["analysis"]))

    def test_measured_pattern_guides_the_next_step_across_symptoms(self):
        high = prepare_delivery(base("high_latency"), monitor_samples=samples(36, 30),
                                capabilities={"network_check": True})
        self.assertEqual(high["repair_plan"]["manual"][0]["id"], "performance_check")
        self.assertIn("负载", high["analysis"]["direction"])
        self.assertFalse(high["repair_plan"]["agent"])
        slow = prepare_delivery(base("performance"), monitor_samples=samples(190, 60))
        self.assertIn("网络", slow["analysis"]["direction"])
        self.assertNotIn("阴影", str(slow["repair_plan"]["manual"]))

    def test_a_combined_file_is_kept_separate_from_an_unrelated_ping_trace(self):
        from scripts.collect_monitor import load_monitors
        with tempfile.TemporaryDirectory() as root:
            a, b = Path(root)/"p.csv", Path(root)/"pf.csv"
            a.write_text("elapsed_s,game_ping_ms\n0,243\n1,221\n")
            b.write_text("elapsed_s,game_ping_ms,fps\n" + "".join(
                f"{i},{40 if i < 7 else 120},60\n" for i in range(15)))
            traces = load_monitors([a,b])
            self.assertNotIn("game_timing", traces[0])
            self.assertEqual(traces[1]["game_timing"]["pattern"], "network")
            self.assertFalse(traces[1]["game_timing"]["cross_file"])
            from scripts.diagnosis_summary import build_summary
            report = prepare_delivery(dict(base(), generated_at_utc="2026-12-25T12:00:00Z", monitoring=traces))
            self.assertEqual(build_summary(report)["performance"]["game_ping_ms"],
                             traces[1]["metrics"]["game_ping_ms"]["avg"])

    def test_small_fps_jitter_is_not_drawn_as_a_full_scale_drop(self):
        report = prepare_delivery(base(), monitor_samples=samples(150, 58))
        chart = render_html_report(report).split('class="paired-chart"', 1)[1].split("</article>", 1)[0]
        fps_line = re.search(r'class="series-2"><polyline class="trace-line" points="([^"]+)"', chart)[1]
        values = [float(xy.split(",")[1]) for xy in fps_line.split()]
        self.assertGreater(max(values) - min(values), 0)
        self.assertLessEqual(max(values) - min(values), 2)
        self.assertIn("58–60 FPS", chart)
        self.assertIn("34–150 ms", chart)

    def test_single_screen_and_outside_window_are_not_trends(self):
        single = prepare_delivery(base(), observations={"monitor": samples()[0]})
        self.assertIn("游戏延迟", str(single["analysis"]["basis"]))
        self.assertNotIn("game_timing", single["analysis"]["scope"])
        late = prepare_delivery(base(at="2026-12-25T10:10:00Z"), monitor_samples=samples())
        self.assertEqual(late["analysis"]["scope"]["game_timing"]["pattern"], "insufficient")
        early = prepare_delivery(base(at="2026-12-25T10:00:02Z"), monitor_samples=samples())
        self.assertEqual(early["analysis"]["scope"]["game_timing"]["pattern"], "insufficient")

    def test_separate_files_require_anchors_and_keep_statistics_before_reduction(self):
        from scripts.collect_monitor import load_monitors
        with tempfile.TemporaryDirectory() as root:
            ping, fps = Path(root)/"p.csv", Path(root)/"f.json"
            ping.write_text("elapsed_s,游戏延迟(ms)\n" + "".join(
                f"{i},{40 if i < 210 else 140}\n" for i in range(400)), encoding="utf-8")
            fps.write_text(json.dumps([{"elapsed_s": i+0.1, "fps": 60} for i in range(400)]))
            relative = load_monitors([ping, fps])
            self.assertNotIn("game_timing", prepare_delivery(dict(base(), monitoring=relative))["analysis"]["scope"])
            aligned = load_monitors([ping, fps], start_at="2026-12-25T10:00:00Z")
            result = prepare_delivery(dict(base(), monitoring=aligned))["analysis"]["scope"]["game_timing"]
            self.assertEqual(result["pattern"], "network")
            self.assertGreaterEqual(result["count"], 399)
            self.assertLessEqual(len(result["points"]), 96)

    def test_summary_keeps_only_the_covered_interval_for_either_branch(self):
        from scripts.diagnosis_summary import build_summary
        for branch in ("high_latency", "performance"):
            with self.subTest(branch=branch):
                data = dict(base(branch, "2026-12-25T18:00:12+08:00"), generated_at_utc="2026-12-25T10:30:00Z")
                rows = samples(130, 39)
                rows[-1]["readings"] = {"fps": 4, "game_ping_ms": 59000}
                report = prepare_delivery(data, monitor_samples=rows)
                self.assertEqual(report["analysis"]["scope"]["trace_offsets"], [12.0])
                perf = build_summary(report)["performance"]
                self.assertAlmostEqual(perf["sample_fps"], (60 * 4 + 39 * 3) / 7, places=3)
                self.assertAlmostEqual(perf["game_ping_ms"], (34 * 4 + 130 * 3) / 7, places=3)
                from scripts.report_support_bundle import share_summaries
                texts = share_summaries(report)
                self.assertIn("监测均值", texts["support"])
                self.assertIn("ms 游戏延迟", texts["support"])
                self.assertNotIn("59000", texts["support"])
                self.assertNotIn("监测均值", texts["community"])
                data["input"]["incident_at"] = "2026-12-25T10:03:00Z"
                self.assertEqual(build_summary(prepare_delivery(data, monitor_samples=rows))["performance"], {})

    def test_regular_ping_at_second_boundary_matches_presentmon_only_once(self):
        from scripts.collect_monitor import load_monitors
        with tempfile.TemporaryDirectory() as root:
            ping, display = Path(root)/"ping.csv", Path(root)/"frames.csv"
            ping.write_text("elapsed_s,game_ping_ms\n" + "".join(
                f"{i},{40 if i < 7 else 140}\n" for i in range(15)), encoding="utf-8")
            display.write_text("Application,TimeInSeconds,MsBetweenDisplayChange\n" + "".join(
                f"X6Game.exe,{i / 50},20\n" for i in range(750)), encoding="utf-8")
            rows = load_monitors([display, ping], start_at="2026-12-25T10:00:00Z")
            pair = prepare_delivery(dict(base(), monitoring=rows))["analysis"]["scope"]["game_timing"]
            self.assertTrue(pair["displayed"] and pair["cross_file"])
            self.assertEqual(pair["count"], 14)
            self.assertEqual(pair["fps"], [50, 50])
            self.assertEqual(pair["pattern"], "network")

    def test_a_frame_rate_sample_after_the_event_is_not_pre_incident_evidence(self):
        from scripts.game_timing import pair_channels
        from scripts.player_context import timestamp
        start = timestamp("2026-12-25T10:00:00Z")
        times = list(range(0, 17, 2))
        result = pair_channels([(start, (times, [38]*9), None, False),
                                (start, None, ([t+.2 for t in times], [60]*6+[20]*3), False)],
                               "2026-12-25T10:00:12Z")
        self.assertEqual(result["used"], 5)
        self.assertEqual(result["pattern"], "insufficient")
