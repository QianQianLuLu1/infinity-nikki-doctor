"""Tests for no-admin deep sampling (M3/T5)."""

from __future__ import annotations

import json
import unittest
from unittest import mock

from scripts import collect_deep_sampler as deep_sampler
from scripts.collect_deep_sampler import build_sampler_script, collect_deep_profile, summarize_samples


def _sample(**kw):
    base = {
        "cpu_percent": 40.0,
        "available_mb": 8000.0,
        "pages_per_sec": 12.0,
        "pagefile_percent": 20.0,
        "disk_queue": 0.4,
        "gpu_max_percent": 60.0,
    }
    base.update(kw)
    return base


def _env(stdout: str = "", ok: bool = True, error: str | None = None) -> dict:
    return {"ok": ok, "stdout": stdout, "returncode": 0 if ok else 1, "elapsed_ms": 5, "error": error}


class TestSamplerScript(unittest.TestCase):
    def test_script_is_ascii_and_bounded(self):
        script = build_sampler_script(3)
        self.assertTrue(script.isascii())
        self.assertIn("$i -lt 3", script)
        self.assertNotIn("__SAMPLES__", script)

    def test_out_of_range_seconds_rejected(self):
        for bad in (0, 16, -1):
            with self.assertRaises(ValueError):
                build_sampler_script(bad)


class TestSummarize(unittest.TestCase):
    def test_normal_samples(self):
        res = summarize_samples([_sample(), _sample(cpu_percent=50.0, gpu_max_percent=70.0)], 5)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["sample_count"], 2)
        cpu = [c for c in res["counters"] if c["counter"] == "cpu_percent"][0]
        self.assertEqual(cpu["min"], 40.0)
        self.assertEqual(cpu["max"], 50.0)
        self.assertEqual(cpu["avg"], 45.0)
        self.assertEqual(res["findings"], [])

    def test_threshold_findings_sorted_by_severity(self):
        res = summarize_samples([
            _sample(pagefile_percent=91.0, disk_queue=6.5, gpu_max_percent=99.0, cpu_percent=95.0, available_mb=800.0),
        ], 5)
        codes = [f["code"] for f in res["findings"]]
        self.assertIn("pagefile_pressure", codes)
        self.assertIn("disk_queue_pressure", codes)
        self.assertIn("gpu_saturation", codes)
        self.assertIn("cpu_saturation", codes)
        self.assertIn("low_available_memory", codes)
        self.assertEqual(codes[0], "pagefile_pressure")
        for f in res["findings"]:
            self.assertEqual(f["evidence_level"], "技术推断")

    def test_partial_counters_still_reported(self):
        res = summarize_samples([{"cpu_percent": 10.0}, {"cpu_percent": "20.5"}], 2)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(len(res["counters"]), 1)
        self.assertEqual(res["counters"][0]["max"], 20.5)

    def test_no_usable_samples(self):
        res = summarize_samples([{}, {"cpu_percent": None}], 5)
        self.assertEqual(res["status"], "unavailable")
        self.assertEqual(res["findings"], [])
        self.assertIn("未采到", res["note"])


class TestCollectDeepProfile(unittest.TestCase):
    def test_ok_roundtrip(self):
        payload = json.dumps({"samples": [_sample(), _sample(gpu_max_percent=97.0)], "sample_count": 2})
        with mock.patch.object(deep_sampler, "run_powershell_script", return_value=_env(payload)):
            res = collect_deep_profile(2)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["sample_count"], 2)
        self.assertIn("gpu_saturation", [f["code"] for f in res["findings"]])

    def test_timeout(self):
        with mock.patch.object(deep_sampler, "run_powershell_script", return_value=_env(ok=False, error="只读脚本执行超时（>3 秒）")):
            res = collect_deep_profile(3)
        self.assertEqual(res["status"], "timeout")
        self.assertEqual(res["counters"], [])

    def test_non_json_output(self):
        with mock.patch.object(deep_sampler, "run_powershell_script", return_value=_env("not json at all")):
            res = collect_deep_profile(3)
        self.assertEqual(res["status"], "error")
        self.assertIn("JSON", res["note"])

    def test_nonzero_exit(self):
        with mock.patch.object(deep_sampler, "run_powershell_script", return_value=_env(ok=False, error="PowerShell 退出码 1")):
            res = collect_deep_profile(3)
        self.assertEqual(res["status"], "error")

    def test_invalid_seconds(self):
        for bad in (0, 99, True):
            res = collect_deep_profile(bad)  # type: ignore[arg-type]
            self.assertEqual(res["status"], "error")
            self.assertEqual(res["counters"], [])


if __name__ == "__main__":
    unittest.main()