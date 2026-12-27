"""Inputs are simulated. No active game or vendor tools are needed."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.validate import ValidationError


class ImportTests(unittest.TestCase):
    def load(self, content, suffix=".csv", **kwargs):
        from scripts.collect_monitor import load_monitor
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ("测试 private" + suffix)
            path.write_bytes(content if isinstance(content, bytes) else content.encode())
            return load_monitor(path, **kwargs)

    def test_csv_units_clock_and_privacy(self):
        trace = self.load("at,GPU 温度 [°C],显存占用 [GB],FPS,Nickname\n"
                          "2026-12-22T23:00:00+08:00,62,5.5,60,secret\n"
                          "2026-12-22T23:00:02+08:00,72,6,42,secret")
        self.assertEqual(trace["start_utc"], "2026-12-22T15:00:00+00:00")
        self.assertEqual(trace["metrics"]["vram_mb"]["min"], 5632)
        self.assertEqual(trace["metrics"]["gpu_c"]["max"], 72)
        self.assertEqual(trace["duration_s"], 2)
        self.assertNotIn("secret", str(trace))
        self.assertNotIn("private", str(trace))
        self.assertFalse(trace["frames"], "FPS readings are not individual frame intervals")

    def test_compact_json_has_spike_no_raw_data(self):
        rows = [{"elapsed_s": i, "readings": {"cpu_pct": 100 if i == 89 else 5,
                                               "gpu_w": 160, "secret": 5000}} for i in range(500)]
        trace = self.load(json.dumps({"samples": rows}), ".json")
        self.assertIn("relative", trace["warnings"])
        self.assertIn([89, 100], trace["metrics"]["cpu_pct"]["points"])
        self.assertLessEqual(len(trace["metrics"]["cpu_pct"]["points"]), 96)
        self.assertNotIn("secret", str(trace))
        self.assertEqual(trace["metrics"]["gpu_w"]["avg"], 160)
        for raw in ('[{"elapsed_s":0,"gpu_w":1,"gpu_w":3}]', '[{"elapsed_s":0,"gpu_w":NaN}]',
                    '[{"elapsed_s":0,"gpu_pct":101}]', '[{"elapsed_s":0,"cpu_w":false}]',
                    '[{"elapsed_s":2,"fps":60},{"elapsed_s":1,"fps":88}]'):
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                self.load(raw, ".json")

    def test_input_is_local_read_only_and_never_an_export_target(self):
        from scripts.collect_monitor import load_monitor
        from scripts.report_writer import write_report_file
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "original.csv"
            value = "elapsed_s,fps\n0,50\n1,60"
            path.write_text(value)
            with self.assertRaises(ValidationError):
                write_report_file(path, "replacement", force=True, fmt="monitor")
            self.assertEqual(path.read_text(), value)
            link = path.with_name("link.csv")
            link.hardlink_to(path)
            for candidate in (path, link):
                with self.assertRaises(ValidationError):
                    load_monitor(candidate)
            link.unlink()
            try:
                link.symlink_to(path)
            except OSError:
                pass  # Windows may restrict symlinks. Hard links above require no special privilege.
            else:
                with self.assertRaises(ValidationError):
                    load_monitor(link)

    def test_ambiguous_or_changed_headers_are_never_merged(self):
        first = "Date,Time,CPU Package [°C],GPU Temperature [°C]\n2026-12-26,12:00:00,65,75\n"
        changed = "Date,Time,GPU Temperature [°C],CPU Package [°C]\n2026-12-26,12:00:02,79,63"
        for table in (first + changed, "at,elapsed_s,fps\n2026-12-26T12:00:00Z,42,60",
                      "elapsed_s,gpu_pct,fps\n0,98,50\n0,99,42"):
            with self.subTest(table=table), self.assertRaises(ValidationError):
                self.load(table)
        with self.assertRaises(ValidationError):
            self.load(first, gpu_index=2)

    def test_presentmon_missing_timestamps_and_impossible_intervals(self):
        header = "Application,CPUStartTime,DisplayedTime,FrameType\n"
        for bad in ("1e-310", "Infinity", "nan", "-0.01", "86400001"):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                self.load(header + "X6Game.exe,0," + bad + ",Application")
        trace = self.load(header + "X6Game.exe,120,18,Application\nX6Game.exe,NA,10,Generated\n"
                          "X6Game.exe,160,20,Application")
        self.assertEqual(trace["skipped"], 1)
        self.assertEqual(trace["frames"]["display"]["count"], 2)
        self.assertEqual(trace["first_s"], .12)
        self.assertEqual(trace["duration_s"], .16)

    def test_hwinfo_locale_units_footer_and_duplicate_sensor(self):
        header = "Date;Time;CPU Package [°C];GPU Temperature [°C];GPU Temperature [°C];GPU Power [W];GPU Clock [MHz];GPU Memory Allocated [MB];\n"
        raw = (header + "24.12.2026;23:59:59.500;65,5;61;72;110;1200;5500;\n" +
               header + "25.12.2026;00:00:01.500;67;64;77;115,5;1400;6000;\n" + header + ";;CPU model;Private-GPU;;\n")
        unknown = self.load(raw.encode("cp1252"))
        self.assertIsNone(unknown["start_utc"])
        self.assertNotIn("gpu_c", unknown["metrics"])
        self.assertIn("ambiguous", unknown["warnings"])
        self.assertNotIn("Private", str(unknown))
        known = self.load(raw, offset="+08:00", gpu_index=2)
        self.assertEqual(known["source"], "hwinfo")
        self.assertEqual(known["start_utc"], "2026-12-24T15:59:59.500000+00:00")
        self.assertEqual(known["duration_s"], 2)
        self.assertEqual(known["sample_count"], 2)
        self.assertEqual(known["metrics"]["gpu_c"]["min"], 72)
        self.assertEqual(known["metrics"]["cpu_c"]["min"], 65.5)
        self.assertEqual(known["metrics"]["gpu_w"]["max"], 115.5)
        self.assertEqual(known["metrics"]["vram_mb"]["max"], 6000)
        self.assertEqual(known["metrics"]["gpu_mhz"]["max"], 1400)

    def test_presentmon_application_display_and_generation_are_distinct(self):
        header = "Application,ProcessID,SwapChainAddress,CPUStartTime,FrameTime,DisplayedTime,FrameType\n"
        frames = "".join(f"X6Game-Win64-Shipping.exe,456,0xaaaa,{10*i},{10 if i < 99 else 110},5,Application\n"
                         for i in range(100))
        other = "other.exe,123,0xff,1010,400,440,Application\n"
        generated = "X6Game-Win64-Shipping.exe,456,0xaaaa,1120,4,8,AMD AFMF\n"
        trace = self.load(header + frames + other + generated, start_at="2026-12-24T18:00:00Z")
        self.assertEqual(trace["source"], "presentmon")
        self.assertEqual(trace["duration_s"], 1.12)
        self.assertNotIn("0xaaaa", str(trace))
        self.assertNotIn("other.exe", str(trace))
        app = trace["frames"]["application"]
        self.assertEqual(app["count"], 100)
        self.assertAlmostEqual(app["avg_fps"], 90.91, places=2)
        self.assertEqual(app["low_1"], 9.09)
        self.assertEqual((app["p95_ms"], app["p99_ms"], app["long_count"]), (10, 10, 1))
        self.assertEqual(trace["frames"]["display"]["count"], 101)
        self.assertEqual(trace["frames"]["generated"]["count"], 1)
        self.assertIsNone(trace["frames"]["generated"]["low_1"])
        with self.assertRaises(ValidationError):
            self.load(header + other)
        with self.assertRaises(ValidationError):
            self.load(header + frames + generated.replace("0xaaaa", "0xbbbb"))

    def test_presentmon_clock_modes_and_dropped_frames(self):
        for clock, first, last, interval, expected in (
            ("TimeInSeconds", "0", "0.03", "msBetweenPresents", "present"),
            ("CPUStartTime", "0", "30", "FrameTime", "cpu"),
            ("CPUStartTimeInMs", "0", "30", "MsBetweenAppStart", "cpu"),
            ("CPUStartTimeInSeconds", "0", "0.03", "MsBetweenAppStart", "cpu"),
            ("CPUStartDateTime", "2026-1-2 7:00:00.000000000", "2026-1-2 7:00:00.030000000", "FrameTime", "cpu"),
            ("CPUStartQPCTime", "1024", "1054", "FrameTime", "cpu"),
        ):
            with self.subTest(clock=clock):
                raw = ("Application,ProcessID,SwapChainAddress," + clock + "," + interval + ",DisplayedTime\n"
                       f"X6Game.exe,1,xyz,{first},30,30\nX6Game.exe,1,xyz,{last},30,NA")
                result = self.load(raw, offset="+08:00")
                self.assertEqual(result["duration_s"], .03)
                self.assertEqual(result["frames"][expected]["count"], 2)
                self.assertEqual(result["frames"]["display"]["count"], 1)
                self.assertIsNone(result["frames"][expected]["p95_ms"])
                if clock.endswith("DateTime"):
                    self.assertEqual(result["start_utc"], "2026-01-01T23:00:00+00:00")


class LiveTests(unittest.TestCase):
    def test_timed_counters_and_no_fake_sensor_values(self):
        from scripts.collect_monitor import collect_live
        with patch("scripts.collect_monitor.run_powershell_script") as gateway:
            for seconds in (-1, 0, 601, True, 2.3, "1;bad"):
                with self.assertRaises(ValidationError):
                    collect_live(seconds)
            gateway.assert_not_called()
            gateway.return_value = {"ok": True, "stdout": json.dumps([
                {"at": "2026-12-22T12:12:12.000Z", "cpu_pct": 13, "vram_mb": 5900, "gpu_c": 65},
                {"at": "2026-12-22T12:12:14.337Z", "cpu_pct": 41, "available_mb": 1400}])}
            result = collect_live()
            self.assertEqual(result["duration_s"], 2.337)
            self.assertEqual(result["source"], "windows")
            self.assertEqual(result["metrics"]["cpu_pct"]["avg"], 27)
            self.assertNotIn("gpu_c", result["metrics"])
            self.assertNotIn("fps", result["metrics"])
            self.assertEqual(result["requested_s"], 120)
            gateway.return_value = {"ok": False, "error": "private path"}
            result = collect_live(3)
            self.assertNotIn("private", str(result))
            self.assertEqual(result["sample_count"], 0)
