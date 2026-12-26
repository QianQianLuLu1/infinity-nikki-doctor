"""Tests for the M3 capability matrix runner (pure build/render paths + CLI contract)."""

from __future__ import annotations

import unittest

from scripts.matrix_run import _CAPABILITIES, build_matrix, render_matrix_markdown

_FULL_REPORT = {
    "generated_at_utc": "2026-01-01T00:00:00+00:00",
    "skill_version": "0.4.0",
    "schema_version": "m2.v1",
    "lang": "zh-CN",
    "game_discovery": {"found": True, "source": "candidate"},
    "storage": {"drive": "C:", "free_gb": 100.0},
    "gpu": {"has_discrete_gpu": True, "adapters": [{"name": "RTX", "gpu_kind": "discrete", "driver_version": "1.2.3.4"}]},
    "system": {"os_caption": "Windows 11", "os_build": "26100", "total_ram_gb": 16, "pagefile": {"policy": "auto"}},
    "processes": {"items": [{"key": "rtss"}], "window_scan": {"status": "ok", "scanned_window_count": 5}},
    "runtime_libs": {"missing_critical": [], "vc_runtime": {}, "dotnet": {}},
    "shader_caches": [{"exists": True}, {"exists": False}],
    "game_layout": {"available": True, "saved_dirs": ["Saved"]},
    "game_config": {"psoversion": {"status": "ok"}, "user_settings": {"status": "ok"}},
    "crash_evidence": {"dumps_metadata": {"count": 1, "structure": {"items": [{"file_hint": "dmp"}]}}},
    "deep_profile": {"enabled": True, "status": "ok", "sample_count": 3, "duration_sec": 3},
    "probes": [
        {"name": "game_logs_and_crashes", "status": "ok"},
        {"name": "crash_context_parse", "status": "ok"},
        {"name": "wer_report_scan", "status": "ok"},
        {"name": "event_log_parse", "status": "ok"},
        {"name": "dump_structure_parse", "status": "ok"},
    ],
    "scope_notice": {"covered": "x", "not_covered": "y"},
}


class TestBuildMatrix(unittest.TestCase):
    def test_rows_cover_every_declared_capability(self):
        matrix = build_matrix(_FULL_REPORT)
        keys = [r["key"] for r in matrix["rows"]]
        self.assertEqual(keys, [k for k, _ in _CAPABILITIES])
        self.assertEqual(matrix["summary"]["total"], len(_CAPABILITIES))

    def test_all_ok_report_has_no_failures(self):
        matrix = build_matrix(_FULL_REPORT)
        self.assertEqual(matrix["summary"]["fail"], 0)
        self.assertGreaterEqual(matrix["summary"]["ok"], 15)

    def test_nonempty_placeholders_do_not_prove_collection(self):
        report = {"system": {"pagefile": {"policy": "unknown"}},
                  "runtime_libs": {"available": False, "missing_critical": []},
                  "game_layout": {"available": False, "saved_dirs": []}}
        rows = {row["key"]: row for row in build_matrix(report)["rows"]}
        for key in ("runtime_libraries", "memory_pagefile", "private_cache_meta"):
            self.assertEqual("degraded", rows[key]["grade"])
        self.assertNotIn("missing=0", rows["runtime_libraries"]["note"])

    def test_missing_evidence_degrades_instead_of_failing(self):
        matrix = build_matrix({})
        summary = matrix["summary"]
        self.assertEqual(summary["fail"], 0)
        self.assertGreater(summary["degraded"], 0)
        self.assertLess(summary["coverage_pct"], 50)

    def test_deep_disabled_is_reported_as_skipped(self):
        report = dict(_FULL_REPORT, deep_profile={"enabled": False})
        row = next(r for r in build_matrix(report)["rows"] if r["key"] == "deep_sampling")
        self.assertEqual(row["status"], "skipped")
        self.assertEqual(row["grade"], "degraded")

    def test_unknown_probe_status_is_conservative(self):
        report = dict(_FULL_REPORT, probes=[{"name": "wer_report_scan", "status": "timeout"}])
        row = next(r for r in build_matrix(report)["rows"] if r["key"] == "wer_scan")
        self.assertEqual(row["grade"], "fail")

    def test_matrix_never_leaks_raw_private_fields(self):
        report = dict(_FULL_REPORT)
        report["game_discovery"] = {"found": True, "source": "explicit", "install_dir": "C:\\Secret\\Path\\X6Game"}
        blob = repr(build_matrix(report))
        self.assertNotIn("Secret", blob)


class TestRenderMatrix(unittest.TestCase):
    def test_markdown_has_header_table_and_summary(self):
        md = render_matrix_markdown(build_matrix(_FULL_REPORT))
        self.assertIn("# M3 真机能力矩阵", md)
        self.assertIn("| 能力项 | 状态 | 判定 | 证据字段 | 备注 |", md)
        self.assertIn("覆盖：", md)
        self.assertEqual(md.count("\n| "), len(_CAPABILITIES) + 1)  # header + one row per capability

    def test_markdown_handles_empty_matrix(self):
        md = render_matrix_markdown({})
        self.assertIn("# M3 真机能力矩阵", md)
        self.assertNotIn("None", md)


class TestCliContract(unittest.TestCase):
    def test_parser_defaults_and_flags(self):
        from scripts.matrix_run import build_parser, _diagnosis_argv

        args = build_parser().parse_args([])
        self.assertEqual(args.deep_seconds, 3)
        self.assertFalse(args.no_deep)
        argv = _diagnosis_argv(args)
        self.assertIn("--deep", argv)
        self.assertIn("--lang", argv)

        args2 = build_parser().parse_args(["--no-deep", "--game-path", "D:\\Game"])
        argv2 = _diagnosis_argv(args2)
        self.assertNotIn("--deep", argv2)
        self.assertIn("--game-path", argv2)


if __name__ == "__main__":
    unittest.main()