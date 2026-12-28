"""M4/T1 adaptive triage contract tests.

Covers: branch data integrity, branch decision, question selection, CLI answer validation,
hypothesis scoring, probe plan/refinement, and end-to-end wiring of the ``triage`` key
(including the ``--no-triage`` rollback to the 0.3.0 pipeline).
"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts import run_diagnosis
from scripts import triage_planner
from scripts.triage_hypothesis import score_hypotheses, top_hypothesis
from scripts.triage_questionnaire import decide_branch, normalize_answers, pick_questions
from scripts.triage_symptom_branches import ALL_PROBES, BRANCHES, branch_meta
from scripts.validate import (
    ValidationError,
    validate_answers,
    validate_symptom,
)

EXPECTED_BRANCHES = {
    "launch_fail", "update_fail", "crash_in_play", "crash_rt",
    "crash_scene", "crash_on_exit", "gpu_timeout", "app_hang", "loading_stall", "performance", "unknown", "login_fail", "disconnect", "high_latency",
}


class TestBranchData(unittest.TestCase):
    def test_all_branches_present(self):
        self.assertEqual(set(BRANCHES), EXPECTED_BRANCHES)
        for key in EXPECTED_BRANCHES:
            meta = branch_meta(key)
            self.assertTrue(meta.get("label"), f"{key} 缺少中文标签")

    def test_skip_probes_are_real_probes(self):
        probe_set = set(ALL_PROBES)
        self.assertEqual(len(probe_set), len(ALL_PROBES), "探针名必须唯一")
        for key in EXPECTED_BRANCHES:
            for probe in branch_meta(key).get("skip_probes") or []:
                self.assertIn(probe, probe_set, f"{key} 跳过了未知探针：{probe}")

    def test_unknown_branch_skips_nothing_core(self):
        skip = set(branch_meta("unknown").get("skip_probes") or [])
        self.assertNotIn("crash_events_query", skip)
        self.assertNotIn("ue_log_parse", skip)
        self.assertNotIn("crash_correlator", skip)

    def test_hypotheses_are_well_formed(self):
        # Same cause id may legitimately appear in several branches; only per-branch uniqueness holds.
        for key in EXPECTED_BRANCHES:
            hyps = branch_meta(key).get("hypotheses") or []
            self.assertTrue(hyps, f"{key} 至少要有 1 个假设")
            local_ids = [h.get("id") for h in hyps]
            self.assertEqual(len(local_ids), len(set(local_ids)), f"{key} 内假设 id 重复")
            for h in hyps:
                hid = h.get("id")
                self.assertTrue(hid, f"{key} 存在无 id 的假设")
                self.assertTrue(h.get("label"), f"{hid} 缺少标签")
                self.assertGreaterEqual(int(h.get("prior") or 0), 0)
                self.assertLessEqual(int(h.get("prior") or 0), 100)
                self.assertIn(h.get("cost"), ("low", "medium", "high"), f"{hid} 成本档不合法")
                self.assertIsInstance(h.get("evidence"), list)

    def test_questions_have_two_or_more_options(self):
        for key in EXPECTED_BRANCHES:
            for q in branch_meta(key).get("questions") or []:
                self.assertTrue(q.get("key"), f"{key} 存在问题缺少 key")
                self.assertTrue(q.get("text"), f"{key}/{q.get('key')} 缺少题干")
                self.assertGreaterEqual(len(q.get("options") or {}), 2, f"{key}/{q.get('key')} 选项过少")


class TestDecideBranch(unittest.TestCase):
    def test_explicit_symptom_wins(self):
        branch, source, words = decide_branch("crash_rt", "打不开闪退", None)
        self.assertEqual((branch, source, words), ("crash_rt", "explicit", []))

    def test_hint_matches_branch_keywords(self):
        branch, source, words = decide_branch(None, "一开光线追踪就闪退", None)
        self.assertEqual(branch, "crash_rt")
        self.assertEqual(source, "hint")
        self.assertTrue(words)

    def test_hint_without_keyword_falls_back_to_unknown(self):
        branch, source, words = decide_branch(None, "就是感觉有点怪", None)
        self.assertEqual((branch, source, words), ("unknown", "default", []))

    def test_answer_can_route_branch(self):
        branch, source, _ = decide_branch(None, None, {"crash_shape": "freeze"})
        self.assertEqual(source, "answer")
        self.assertEqual(branch, "app_hang")


class TestQuestions(unittest.TestCase):
    def test_cap_at_two_and_skip_answered(self):
        meta = branch_meta("unknown")
        first_key = str(meta["questions"][0]["key"])
        picked = pick_questions("unknown", {})
        self.assertLessEqual(len(picked), 2)
        picked_after = pick_questions("unknown", {first_key: "x"})
        self.assertNotIn(first_key, [q["key"] for q in picked_after])

    def test_options_expose_value_and_label(self):
        picked = pick_questions("crash_rt", {})
        self.assertTrue(picked)
        for opt in picked[0]["options"]:
            self.assertTrue(opt.get("value"))
            self.assertTrue(opt.get("label"))


class TestValidation(unittest.TestCase):
    def test_symptom_accepts_auto_and_rejects_junk(self):
        self.assertIsNone(validate_symptom(None))
        self.assertIsNone(validate_symptom("auto"))
        self.assertIsNone(validate_symptom("  "))
        self.assertEqual(validate_symptom("CRASH_RT"), "crash_rt")
        for bad in ("crash", "打不开", "unknown2", "launch"):
            with self.assertRaises(ValidationError):
                validate_symptom(bad)

    def test_answers_parse_and_reject_junk(self):
        self.assertEqual(validate_answers(None), {})
        self.assertEqual(validate_answers("a=1,b=2"), {"a": "1", "b": "2"})
        self.assertEqual(validate_answers("a=1，b=2"), {"a": "1", "b": "2"})
        for bad in ("a", "a=", "=1", "a=1,b=2,c=3,d=4,e=5", "a b=1", "k" * 40 + "=1"):
            with self.assertRaises(ValidationError):
                validate_answers(bad)

    def test_questionnaire_normalize_is_stricter_only(self):
        self.assertEqual(normalize_answers("a=1"), {"a": "1"})
        with self.assertRaises(ValueError):
            normalize_answers("a")


class TestScoring(unittest.TestCase):
    def test_scores_rise_with_matched_evidence_and_rank_first(self):
        hyps = score_hypotheses("crash_rt", {"rt_signature": True})
        self.assertTrue(hyps)
        top = top_hypothesis(hyps)
        self.assertEqual(top["id"], "raytracing_path")
        self.assertIn("rt_signature", top["matched_evidence"])
        self.assertGreaterEqual(top["score"], top["prior"] + 18)
        self.assertEqual([h["rank"] for h in hyps], list(range(1, len(hyps) + 1)))

    def test_no_evidence_keeps_priors_and_caps_at_100(self):
        hyps = score_hypotheses("crash_in_play", {})
        for h in hyps:
            self.assertEqual(h["score"], h["prior"])
            self.assertLessEqual(h["score"], 100)
        self.assertTrue(all(h["basis_note"] for h in hyps))
        for h in hyps:
            self.assertEqual(h["status"], "pending_verification")
            self.assertEqual(h["status_label"], "待验证假设")
            self.assertIsInstance(h["verification"], list)
            self.assertGreaterEqual(len(h["verification"]), 2)

    def test_deferred_evidence_is_not_treated_as_negative(self):
        hyps = score_hypotheses("crash_in_play", {}, deferred={"whea"})
        flagged = [h for h in hyps if "whea" in (h.get("evidence_keys") or [])]
        for h in flagged:
            self.assertIn("whea", h["evidence_deferred"])
            self.assertNotIn("whea", h["matched_evidence"])

    def test_unknown_branch_key_falls_back_to_unknown_table(self):
        unknown_ids = [h.get("id") for h in score_hypotheses("unknown", {})]
        self.assertEqual([h.get("id") for h in score_hypotheses("nope", {})], unknown_ids)


class TestPlanner(unittest.TestCase):
    def test_plan_skips_irrelevant_probes_with_reason(self):
        plan = triage_planner.plan("update_fail", None, None, deep_enabled=False)
        skipped = {s["probe"]: s["reason"] for s in plan["skipped_probes"]}
        self.assertIn("crash_events_query", skipped)
        self.assertIn("event_log_parse", skipped)
        self.assertIn("deep_sampling", skipped)
        self.assertTrue(all(skipped.values()))
        self.assertNotIn("crash_events_query", plan["planned_probes"])
        self.assertIn("ue_log_parse", plan["planned_probes"], "更新失败仍要看日志证据")

    def test_plan_keeps_deep_when_requested(self):
        plan = triage_planner.plan("unknown", None, None, deep_enabled=True)
        self.assertIn("deep_sampling", plan["planned_probes"])

    def test_refine_attaches_hypotheses_flags_and_actions(self):
        plan = triage_planner.plan("crash_rt", None, None, deep_enabled=False)
        snapshot = {
            "crash_evidence": {"signatures": [{"rule_id": "raytracing_error_signature"}], "official_issue_matches": []},
            "quality_budget": {"budget_basis": "local_budget", "budget_mb": 1000,
                               "peak_used_mb": 1400, "over_budget_ratio": 1.4},
            "crash_classification": {"dimensions": {"scene_or_version_issue": {"score": 0}}},
        }
        out = triage_planner.refine(plan, snapshot)
        self.assertTrue(out["evidence_flags"]["rt_signature"])
        self.assertTrue(out["evidence_flags"]["vram_over"])
        self.assertEqual(out["leading_hypothesis"], "raytracing_path")
        self.assertIn("quality_tier_adjust", out["actions_planned"])

    def test_refine_survives_empty_snapshot(self):
        plan = triage_planner.plan("unknown", None, None, deep_enabled=False)
        out = triage_planner.refine(plan, {})
        self.assertIn("hypotheses", out)
        self.assertEqual(sorted(out["evidence_flags"]), sorted(out["evidence_flags"]))
        for value in out["evidence_flags"].values():
            self.assertIsInstance(value, bool)

    def test_engine_ini_conflict_detected(self):
        flags = triage_planner.build_evidence_flags({
            "game_config": {"user_engine_ini": {"exists": True, "overridden_keys": ["r.X"]}},
        })
        self.assertTrue(flags["engine_ini"])
        flags_empty = triage_planner.build_evidence_flags({
            "game_config": {"user_engine_ini": {"exists": True, "overridden_keys": []}},
        })
        self.assertFalse(flags_empty["engine_ini"])


class TestTriageWiring(unittest.TestCase):
    """End-to-end: the triage key appears only when enabled, and drives probe skipping."""

    MINIMAL_BLOCKS = {
        "gpus": [{"Name": "NVIDIA GeForce RTX 4070", "PNPDeviceID": r"PCI\VEN_10DE&DEV_2786",
                  "DriverVersion": "32.0.15.6590", "DriverDate": "2026-11-20T00:00:00Z"}],
        "gpu_preferences": {},
        "logical_disks": [{"DeviceID": "D:", "Size": 500 * (1024 ** 3), "FreeSpace": 300 * (1024 ** 3), "FileSystem": "NTFS"}],
        "processes": [{"ProcessName": "explorer.exe"}],
        "os": [{"TotalVisibleMemorySize": 33554432, "FreePhysicalMemory": 20000000, "Caption": "Microsoft Windows 11"}],
        "computer_system": [{"TotalPhysicalMemory": 34359738368, "AutomaticManagedPagefile": True}],
        "physical_memory": [{"Capacity": 17179869184}, {"Capacity": 17179869184}],
        "pagefile_usage": [{"AllocatedBaseSize": 16384, "CurrentUsage": 1024, "PeakUsage": 2048}],
    }

    def _run(self, argv: list[str]) -> dict:
        fake_discovery = {"found": False, "source": None, "install_dir": None, "x6game_dir": None,
                          "steam_libraries": [], "notes": ["模拟：未安装"]}
        fake_logs = {"status": "ok", "logs": [], "contexts": [], "dumps": [], "stats": {}}
        fake_events = {"ok": True, "status": "ok", "events": [], "count": 0}
        fake_wer = {"status": "ok", "reports": [], "stats": {}}
        with tempfile.TemporaryDirectory() as la_tmp, \
             mock.patch.dict(os.environ, {"LOCALAPPDATA": la_tmp}), \
             mock.patch.object(run_diagnosis, "collect_raw_cim", return_value={"ok": True, "blocks": self.MINIMAL_BLOCKS, "block_errors": {}}), \
             mock.patch.object(run_diagnosis, "discover_game_path", return_value=fake_discovery), \
             mock.patch.object(run_diagnosis, "collect_log_sources", return_value=fake_logs) as logs_spy, \
             mock.patch.object(run_diagnosis, "collect_crash_events", return_value=fake_events), \
             mock.patch.object(run_diagnosis, "collect_wer_files", return_value=fake_wer), \
             mock.patch.object(run_diagnosis, "inspect_game_layout",
                               return_value={"available": False, "notes": ["游戏未安装"]}):
            args = run_diagnosis.build_parser().parse_args(argv)
            rep = run_diagnosis.run_diagnostic(args)
        self._logs_spy = logs_spy
        return rep

    def test_triage_section_present_and_probe_skipped(self):
        rep = self._run(["--format", "json", "--symptom", "update_fail"])
        triage = rep.get("triage")
        self.assertIsInstance(triage, dict)
        self.assertEqual(triage["branch"], "update_fail")
        self.assertEqual(triage["branch_source"], "explicit")
        self.assertEqual(triage["hypotheses"], [])
        self.assertIsNone(triage["leading_hypothesis"])
        self.assertNotIn("crash_events_query", triage["planned_probes"])
        skipped_names = {s["probe"] for s in triage["skipped_probes"]}
        self.assertIn("crash_events_query", skipped_names)
        statuses = {p["name"]: p["status"] for p in rep["probes"]}
        self.assertEqual(statuses.get("crash_events_query"), "skipped")
        self.assertEqual(statuses.get("game_logs_and_crashes"), "ok")
        self.assertTrue(self._logs_spy.called, "保留的日志探针必须真正执行")
        json.dumps(rep, ensure_ascii=False)

    def test_no_triage_keeps_legacy_output_shape(self):
        rep = self._run(["--format", "json", "--no-triage"])
        self.assertNotIn("triage", rep)
        self.assertTrue(self._logs_spy.called, "--no-triage 必须跑完整流水线")
        self.assertFalse(any(p["status"] == "skipped" for p in rep["probes"]))
        self.assertEqual(len(rep["crash_classification"]["dimensions"]), 6)

    def test_invalid_symptom_exits_2_before_probes(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(run_diagnosis, "collect_raw_cim", side_effect=AssertionError("校验前不得启动探针")):
            with _Redirect(out, err):
                code = run_diagnosis.main(["--format", "json", "--symptom", "打不开"])
        self.assertEqual(code, 2)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("参数校验失败", err.getvalue())

    def test_invalid_answer_exits_2_before_probes(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(run_diagnosis, "collect_raw_cim", side_effect=AssertionError("校验前不得启动探针")):
            with _Redirect(out, err):
                code = run_diagnosis.main(["--format", "json", "--answer", "oops"])
        self.assertEqual(code, 2)
        self.assertIn("参数校验失败", err.getvalue())


class _Redirect:
    def __init__(self, out: io.StringIO, err: io.StringIO) -> None:
        self.out, self.err = out, err

    def __enter__(self):
        import contextlib
        self._stack = contextlib.ExitStack()
        self._stack.enter_context(contextlib.redirect_stdout(self.out))
        self._stack.enter_context(contextlib.redirect_stderr(self.err))
        return self

    def __exit__(self, *exc):
        return self._stack.__exit__(*exc)


if __name__ == "__main__":
    unittest.main()
