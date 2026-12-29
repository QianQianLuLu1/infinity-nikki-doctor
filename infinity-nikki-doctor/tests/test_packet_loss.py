"""Percentages are imported observations. No packet is sent by these tests."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.collect_monitor import load_monitor, load_monitors, summarize_observations
from scripts.diagnosis_summary import build_summary, compare_summaries, validate_summary
from scripts.player_context import readings
from scripts.report_decision import prepare_delivery
from scripts.report_html_report import render_html_report
from scripts.report_markdown_report import render_markdown_report
from scripts.report_telemetry import monitor_sections
from scripts.validate import ValidationError
from test_game_ping import base, samples


def observed(trace, when=None, branch="high_latency"):
    return prepare_delivery(dict(base(branch, when), generated_at_utc="2026-12-25T11:00:00Z"),
                            monitor_samples=trace)


class PacketLossTests(unittest.TestCase):
    def test_missing_zero_single_and_untrusted_values(self):
        missing = observed(samples())
        self.assertIn("丢包率未测量", str(missing["analysis"]["limitations"]))
        rows = samples(40, 59)
        for row in rows:
            row["readings"]["packet_loss_pct"] = 0
        report = observed(rows)
        self.assertNotIn("丢包率未测量", str(report["analysis"]))
        self.assertEqual(build_summary(report)["performance"]["packet_loss_pct"], 0)
        self.assertEqual(report["analysis"]["scope"]["game_timing"]["pattern"], "stable")
        report = prepare_delivery(base(), observations={"monitor": rows[0]})
        self.assertIn("丢包率 0 %", str(report["analysis"]["basis"]))
        self.assertNotIn("game_timing", report["analysis"]["scope"])
        for bad in (-1, 101, True, "7%", float("nan")):
            with self.assertRaises(ValueError):
                readings({"packet_loss_pct": bad})

    def test_file_import_percent_boundaries_and_gap(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "ping.csv"
            p.write_text("elapsed_s,游戏延迟(ms),丢包率(%)\n0,20,0\n1,40,2.5%\n2,30,5\n12,120,100\n", encoding="utf8")
            stats = load_monitor(p)["metrics"]
            self.assertEqual(stats["game_ping_ms"]["mean_step_ms"], 15)
            self.assertEqual(stats["game_ping_ms"]["max_step_ms"], 20)
            self.assertEqual(stats["packet_loss_pct"]["positive_spans_s"], [[1,2],[12,12]])
            self.assertEqual(stats["packet_loss_pct"]["peak_s"], 12)
            p.write_text("elapsed_s,fps,packet_loss_pct\n0,60,101\n", encoding="utf8")
            with self.assertRaises(ValidationError):
                load_monitor(p)
            p.write_text("elapsed_s,fps,Packet loss\n0,60,10\n", encoding="utf8")
            self.assertNotIn("packet_loss_pct", load_monitor(p)["metrics"])

    def test_impact_is_based_on_paired_readings_only(self):
        with patch("scripts.collect_win_cim.check_official_connection", side_effect=AssertionError):
            for fps, expected in ((60, "network"), (35, "both")):
                rows = samples(34, fps)
                rows[5]["readings"]["packet_loss_pct"] = 3
                report = observed(rows)
                self.assertEqual(report["analysis"]["scope"]["game_timing"]["pattern"], expected)
                title, _, _, notes, _, _ = next(monitor_sections(report, "zh-CN"))
                self.assertTrue(title.startswith("01 · "))
                self.assertIn("组读数出现丢包", str(notes))
                for render in (render_html_report, render_markdown_report):
                    text = render(report)
                    self.assertIn("丢包率", text)
                    self.assertIn("10 s", text)
                validate_summary(build_summary(report))
            report = observed(rows, branch="disconnect")
            self.assertIn("掉线", report["analysis"]["cause"])
            self.assertIn("丢包", str(report["analysis"]["factors"]))

    def test_no_lookahead_and_no_implicit_cross_file_loss(self):
        rows = samples(36, 30)
        rows[-1]["readings"]["packet_loss_pct"] = 88
        report = observed(rows, "2026-12-25T10:00:12Z")
        self.assertEqual(report["analysis"]["scope"]["game_timing"]["pattern"], "performance")
        self.assertNotIn("packet_loss_pct", build_summary(report)["performance"])
        self.assertNotIn("88%", str(report["analysis"]["basis"]))
        self.assertIn("没有可对应", str(report["analysis"]["scope"]["network_readings"]))
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder)/"ping.json", Path(folder)/"other.json"
            a.write_text(json.dumps(samples(34, 60)))
            b.write_text(json.dumps([{"at": rows[2]["at"], "packet_loss_pct": 80}]))
            pair = load_monitors([a,b])[0]["game_timing"]
            self.assertEqual(pair["pattern"], "stable")
            self.assertNotIn("loss_max_pct", pair)

    def test_same_version_retest_distinguishes_measured_zero_from_missing(self):
        first = build_summary(observed(samples()))
        first["test"]["game_version"] = "3.0"
        second = dict(first, diagnosed_at="2026-12-26T11:00:00Z",
                      performance=dict(first["performance"], packet_loss_pct=0))
        evaluation = compare_summaries(first, second)
        self.assertNotIn("丢包率均值", evaluation["rounds"][0]["context"])
        self.assertIn("丢包率均值 0%", evaluation["rounds"][1]["context"])
        self.assertIn("平均差值", evaluation["rounds"][1]["context"])
        for bad in (True, 100.1, -1):
            with self.assertRaises(ValidationError):
                validate_summary(dict(first, performance={"packet_loss_pct": bad}))

    def test_summary_spans_bounded_and_extrema_preserved(self):
        rows = samples()
        for i, row in enumerate(rows):
            row["readings"]["packet_loss_pct"] = 43 if i % 2 == 0 else 0
        stats = summarize_observations(rows)["metrics"]["packet_loss_pct"]
        self.assertEqual(stats["span_count"], 5)
        self.assertEqual(stats["positive_samples"], 5)
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "loss.json"
            p.write_text(json.dumps([{"elapsed_s": n, "packet_loss_pct": 39.9 if n == 438 else (n%2)}
                                     for n in range(680)]))
            data = load_monitor(p)["metrics"]["packet_loss_pct"]
        self.assertEqual(data["span_count"], 339)
        self.assertEqual(len(data["positive_spans_s"]), 6)
        self.assertEqual(data["peak_s"], 438)
        self.assertIn([438, 39.9], data["points"])
        self.assertLessEqual(len(data["points"]), 96)
