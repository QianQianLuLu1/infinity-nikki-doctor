"""Synthetic, offline incident tests using the same parsers as the CLI."""

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.parse_analysis import build_analysis
from scripts.parse_blame_ranker import classify_crash_dimensions, rank_top_reasons
from scripts.parse_crash_context_parser import parse_crash_contexts
from scripts.parse_crash_correlator import correlate_evidence
from scripts.parse_ue_log_parser import parse_ue_logs
from scripts.triage_planner import plan, refine


def _game(*texts, contexts=None, events=None, **snapshot):
    ue = parse_ue_logs({"logs": [{"head_raw": t.encode(), "path": f"{i}.log"} for i, t in enumerate(texts)]})
    ce = correlate_evidence(ue, contexts, None, events, snapshot, [])
    return {**snapshot, "crash_evidence": ce}


def _context(t, driver="617.42", *, low=False, gpu=True):
    text = f"""<FGenericCrashContext><RuntimeProperties>
    <CrashType>{'GPUCrash' if gpu else 'Crash'}</CrashType>
    <TimeOfCrash>{t}</TimeOfCrash>
    <RHI.AdapterName>NVIDIA GeForce RTX 5070</RHI.AdapterName>
    <RHI.UserDriverVersion>{driver}</RHI.UserDriverVersion>
    <RHI.InternalDriverVersion>32.0.16.{driver.replace('.', '')[-4:]}</RHI.InternalDriverVersion>
    <MemoryStats.TotalPhysicalGB>16</MemoryStats.TotalPhysicalGB>
    <MemoryStats.AvailablePhysical>{(1 if low else 4) * 1024**3}</MemoryStats.AvailablePhysical>
    </RuntimeProperties></FGenericCrashContext>"""
    return {"xml_raw": text.encode()}


def _fixture(key):
    return (ROOT / "tests" / f"sample_ue_{key}.log").read_text("utf-8")


class TestIncidentAnalysis(unittest.TestCase):
    def test_latest_oom_and_explicit_earlier_gpu_are_separate(self):
        for files in (("gpu_crash", "oom"), ("oom", "gpu_crash")):
            report = _game(*map(_fixture, files))
            report["top_reasons"] = rank_top_reasons(report)
            report["crash_classification"] = classify_crash_dimensions(report)
            report["triage"] = refine(plan("gpu_timeout", None, {}, False), report)
            original = copy.deepcopy(report)
            latest = build_analysis(report)
            self.assertEqual("resource_exhaustion", latest["dimension"])
            self.assertEqual("out_of_memory_explicit", latest["rule_ids"][0])
            self.assertEqual("high", latest["confidence"])
            self.assertNotIn("dxgi_device_removed", latest["rule_ids"])
            self.assertIn("15320", str(latest["basis"]))
            self.assertIn("14200", str(latest["basis"]))
            self.assertIn("4070", latest["scope"]["adapter_runtime_info"]["name"])
            earlier = next(s["last_seen_utc"] for s in report["crash_evidence"]["signatures"]
                           if s["rule_id"] == "dxgi_device_removed")
            gpu = build_analysis(report, incident_at=earlier)
            self.assertEqual("gpu_crash", gpu["dimension"])
            self.assertEqual("dxgi_device_removed", gpu["rule_ids"][0])
            self.assertNotIn("out_of_memory_explicit", gpu["rule_ids"])
            self.assertIn("3080", gpu["scope"]["adapter_runtime_info"]["name"])
            self.assertEqual({}, gpu["scope"]["quality_budget"])
            self.assertEqual(original, report)

    def test_unmatched_target_never_reuses_prior_evidence(self):
        report = _game(_fixture("oom"))
        result = build_analysis(report, incident_at="2026-12-26T10:00:00+08:00")
        self.assertEqual("historical", result["status"])
        self.assertTrue(result["scope"]["historical"])
        self.assertEqual([], result["rule_ids"])
        self.assertFalse(result["scope"]["quality_budget"])
        self.assertIsNone(result["dimension"])
        self.assertEqual("insufficient", build_analysis(report, incident_at="2026-12-26T10:00")["status"])

    def test_utc_offsets_and_same_window_competing_games(self):
        report = _game("2026-12-24T10:00:00+08:00 Out of memory",
                       "2026-12-24T02:02:00Z DXGI_ERROR_DEVICE_HUNG")
        latest = build_analysis(report, lang="en")
        self.assertEqual("2026-12-24T02:02:00+00:00", latest["incident_at"])
        self.assertEqual(["dxgi_device_hung"], latest["rule_ids"])
        self.assertIn("rendering", latest["cause"])
        explicit = build_analysis(report, incident_at="2026-12-24T03:00:00+01:00")
        self.assertEqual(["out_of_memory_explicit"], explicit["rule_ids"])

    def test_cross_file_or_stale_samples_cannot_create_overrun(self):
        usage = "2026-12-24T10:00:00Z Local Used: 2200 MB"
        budget = "2026-12-24T10:00:00Z Local Budget: 1200 MB"
        error = "2026-12-24T10:00:01Z DXGI_ERROR_DEVICE_REMOVED"
        for parts in [
            (usage, budget + "\n" + error),
            (usage + "\n" + budget.replace("10:00", "10:15") + "\n" + error,),
            (usage + "\n" + budget.replace("Budget", "Available") + "\n" + error,),
            (usage + "\n" + budget + "\n" + error.replace("10:00", "10:26"),),
        ]:
            result = build_analysis(_game(*parts))
            self.assertEqual(["dxgi_device_removed"], result["rule_ids"])
            self.assertEqual({}, result["scope"]["quality_budget"])
            self.assertNotIn("超过", str(result["basis"]))
        sample = build_analysis(_game("\n".join((usage, budget, error))))
        self.assertEqual(1200, sample["scope"]["quality_budget"]["budget_mb"])

    def test_incomplete_sample_and_separate_head_tail_are_not_a_budget(self):
        ue = parse_ue_logs({"logs": [{"head_raw": b"Local Used: 1200 MB", "tail_raw": b"Local Budget: 700 MB",
                                     "window_noncontiguous": True}]})
        self.assertIsNone(ue["vram_over_subscription"])
        self.assertIsNone(ue["memory_budget"]["local_used_mb"])

    def test_same_rule_in_unrelated_event_cannot_move_game_timestamp(self):
        evt = {"events": [{"kind": "app_error", "occurred_at_utc": "2026-12-24T04:00:00Z",
                           "matched_rule_ids": ["dxgi_device_removed", "dxgi_device_reset"]}]}
        report = _game("2026-12-24T02:00:00Z DXGI_ERROR_DEVICE_REMOVED", events=evt)
        timeline = report["crash_evidence"]["timeline"]
        self.assertEqual(["ue_log", "event_log"], [r["kind"] for r in timeline])
        self.assertIn("02:00", timeline[0]["time_utc"])
        self.assertEqual(["dxgi_device_removed", "dxgi_device_reset"], timeline[1]["matched_rule_ids"])
        self.assertIsNone(timeline[1]["signature_rule_id"])
        self.assertEqual("medium", build_analysis(report)["confidence"])

    def test_same_source_repetition_is_not_independent_corroboration(self):
        game = "2026-12-24T02:00:00Z DXGI_ERROR_DEVICE_REMOVED\n" * 3
        report = _game(game)
        self.assertTrue(report["crash_evidence"]["signatures"][0]["corroborated"])
        self.assertEqual("medium", build_analysis(report)["confidence"])
        evt = {"events": [{"kind": "app_error", "occurred_at_utc": "2026-12-24T02:00:10Z",
                           "matched_rule_ids": ["dxgi_device_removed"]}]}
        self.assertEqual("high", build_analysis(_game(game, events=evt))["confidence"])

    def test_driver_timeout_is_associated_only_with_game_or_requested_time(self):
        event = {"events": [{"kind": "display_timeout", "occurred_at_utc": "2026-12-24T02:00:10Z",
                             "matched_rule_ids": ["display_driver_timeout_4101"]}]}
        alone = _game(events=event)
        self.assertEqual("insufficient", build_analysis(alone)["status"])
        self.assertEqual("low", build_analysis(alone, incident_at="2026-12-24T02:00:00Z")["confidence"])
        combined = _game("2026-12-24T02:00:00Z DXGI_ERROR_DEVICE_REMOVED", events=event)
        decision = build_analysis(combined)
        self.assertIn("驱动超时", decision["cause"])
        self.assertIn("4101", str(decision["basis"]))

    def test_static_scores_and_prior_are_not_direct_evidence(self):
        report = _game(system_policy={"findings": [{"code": "tdr_detection_disabled", "severity": "high"}]})
        report["top_reasons"] = rank_top_reasons(report)
        report["triage"] = refine(plan("gpu_timeout", None, {}, False), report)
        report["crash_classification"] = classify_crash_dimensions(report)
        self.assertEqual("system_policy", report["crash_classification"]["leading_dimension"])
        result = build_analysis(report)
        self.assertEqual("insufficient", result["status"])
        self.assertIsNone(result["dimension"])
        self.assertEqual([], result["rule_ids"])
        self.assertTrue(result["basis"] and result["direction"])
        report["crash_evidence"]["sources_summary"]["event_log"]["kernel_power_41_count"] = 1
        self.assertIn("41", str(build_analysis(report)["basis"]))

    def test_fatal_hardware_signal_pauses_testing_even_if_an_old_record(self):
        evt = {"events": [{"kind": "whea", "occurred_at_utc": "2026-12-24T02:00:10Z",
                           "matched_rule_ids": ["whea_fatal_hardware_error"]}]}
        for logs in ([], [_fixture("oom")]):
            result = build_analysis(_game(*logs, events=evt))
            self.assertTrue(result["scope"]["fatal_hardware_error"])
            self.assertIn("暂停", result["direction"])

    def test_gpu_context_has_overlapping_counts_and_changed_driver_limit(self):
        contexts = parse_crash_contexts([
            _context(f"2026-12-2{i}T01:00:00Z", "617.42" if i > 2 else "616.56", low=i > 1)
            for i in range(5)], [])
        report = _game(contexts=contexts)
        result = build_analysis(report)
        self.assertEqual("likely", result["status"])
        self.assertIn("5 份", str(result["basis"]))
        self.assertIn("其中 3 份", str(result["basis"]))
        self.assertIn("更换显卡驱动前后", str(result["factors"]))
        self.assertIn("内存紧张", result["cause"])
        self.assertIn("low_free_ram_pressure", result["rule_ids"])
        gpu = {"adapters": [{"gpu_kind": "discrete", "name": "RTX 5070", "driver_version": "32.0.16.9999"}]}
        historical = build_analysis(_game(contexts=contexts, gpu=gpu))
        self.assertEqual("historical", historical["status"])
        self.assertIn("旧记录", historical["cause"])
        self.assertTrue(historical["scope"]["driver_changed_since_log"])
        self.assertEqual([], historical["rule_ids"])

    def test_non_gpu_crash_cannot_establish_cross_driver_recurrence(self):
        ctx = parse_crash_contexts([_context("2026-12-24T02:00:00Z"),
                                    _context("2026-12-25T02:00:00Z"),
                                    _context("2026-12-23T02:00:00Z", "616.56", gpu=False)], [])
        self.assertFalse(ctx["aggregates"]["multi_driver_recurrence"])

    def test_legacy_context_and_timeline_do_not_double_count(self):
        entries = [_context(f"2026-12-2{i}T01:00:00Z", low=i > 1) for i in range(5)]
        report = _game(contexts=parse_crash_contexts(entries, []))
        ce = report["crash_evidence"]
        del ce["incident_records"]
        for ctx in ce["context_excerpts_summary"]:
            del ctx["matched_rule_ids"]
        decision = build_analysis(report)
        self.assertIn("共 5 份", decision["basis"][0])
        self.assertIn("其中 3 份", decision["basis"][0])

    def test_pak_failure_and_shader_failure_have_different_implications(self):
        pak = build_analysis(_game(_fixture("cache_corrupt")))
        self.assertEqual(["pak_iostore_corruption"], pak["rule_ids"])
        self.assertNotIn("缓存", pak["cause"])
        shader = build_analysis(_game("2026-12-24T02:00:00Z Shader compilation failed"))
        self.assertEqual(["shader_compile_failure"], shader["rule_ids"])
        self.assertIn("缓存", str(shader["limitations"]))

    def test_loading_failures_honor_confirmed_component_status(self):
        report = _game("2026-12-24T02:00:00Z STATUS_DLL_NOT_FOUND", runtime_libs={
            "missing_critical": [{"name": "dxgi.dll", "arch": "x64"}],
            "vc_runtime": {"x64": {"status": "not_installed"}, "x86": {"status": "unknown"}}})
        result = build_analysis(report)
        self.assertIn("dxgi.dll", str(result["factors"]))
        self.assertIn("VC++ x64", str(result["factors"]))
        self.assertNotIn("x86", str(result["factors"]))
        report["runtime_libs"]["available"] = False
        self.assertFalse(build_analysis(report)["factors"])

    def test_unavailable_times_and_partial_probes_stay_uncertain(self):
        report = _game("DXGI_ERROR_DEVICE_HUNG", "Out of memory")
        self.assertEqual("insufficient", build_analysis(report)["status"])
        missing = build_analysis({"probes": [{"name": "ue_log_parse", "status": "error"},
                                             {"name": "crash_events_query", "status": "skipped"}]})
        self.assertIn("失败", str(missing["limitations"]))
        self.assertIn("跳过", str(missing["limitations"]))


if __name__ == "__main__":
    unittest.main()
