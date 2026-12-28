"""Exercise the same evidence → triage → candidates → reboot path used by the CLI."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.actions_catalog import build_actions
from scripts.actions_restart_gate import build_restart_gate
from scripts.collect_system_policy import build_system_policy
from scripts.triage_planner import plan, refine
from scripts.triage_symptom_branches import BRANCH_KEYS


def _snapshot(*signatures):
    return {"crash_evidence": {"signatures": [{"rule_id": rule} for rule in signatures]}}


def _run(snapshot, branch="unknown", answers=None):
    triage = refine(plan(branch, None, answers, False), snapshot)
    actions = build_actions(snapshot, triage)
    return triage, {a["id"]: a for a in actions["items"]}


class TestSymptomRouting(unittest.TestCase):
    def test_hint_specificity_and_probe_coverage(self):
        for hint, expected in [
            ("启动就闪退", "launch_fail"), ("点开始，白屏后自动退出", "launch_fail"),
            ("登录界面进不去", "launch_fail"), ("游戏更新下载失败", "update_fail"),
            ("启动器更新失败", "update_fail"), ("下载资源卡死", "update_fail"),
            ("检查下载数据卡在 60%", "update_fail"), ("更新后闪退", "crash_in_play"),
            ("更新后点开始就闪退", "launch_fail"), ("更新后传送到同一张地图闪退", "crash_scene"),
            ("玩一会儿过场动画闪退", "crash_scene"), ("更新后打开光线追踪就闪退", "crash_rt"),
            ("玩一会开启光追后黑屏", "crash_rt"), ("退出游戏时崩溃", "crash_on_exit"),
            ("启动时弹窗 DXGI_ERROR_DEVICE_REMOVED", "gpu_timeout"),
            ("GPU Crashed or D3D Device Removed", "gpu_timeout"),
            ("玩着突然退回桌面", "crash_in_play"), ("闪退", "unknown"),
        ]:
            with self.subTest(hint=hint):
                p = plan(None, hint, {}, False)
                self.assertEqual(p["branch"], expected)
                self.assertLessEqual(len(p["questions"]), 2)
                if expected != "update_fail":
                    self.assertIn("event_log_parse", p["planned_probes"])
        self.assertIn("更新后", str(plan(None, "更新后闪退", {}, False)["notes"]))

    def test_loading_needs_the_stage_before_skipping_event_logs(self):
        p = plan(None, "卡在加载界面", None, False)
        self.assertEqual("loading_stall", p["branch"])
        self.assertIn("event_log_parse", p["planned_probes"])
        self.assertEqual(["loading_stage", "loading_progress"], [q["key"] for q in p["questions"]])
        for value, expected in [("launcher", "update_fail"), ("login", "loading_stall"), ("scene", "loading_stall")]:
            followup = plan(None, "卡在加载界面", {"loading_stage": value}, False)
            self.assertEqual(expected, followup["branch"])
            self.assertNotIn("loading_stage", [q["key"] for q in followup["questions"]])

    def test_explicit_deep_is_never_described_as_disabled(self):
        for branch in BRANCH_KEYS:
            self.assertIn("deep_sampling", plan(branch, None, None, True)["planned_probes"])

    def test_only_unanswered_questions_and_no_replay(self):
        self.assertEqual(plan(None, "更新失败", {"stage": "after"}, False)["branch"], "launch_fail")
        self.assertEqual(plan("update_fail", None, {"stage": "after"}, False)["branch"], "update_fail")
        self.assertIn("启动报错", str(plan("update_fail", None, {"stage": "after"}, False)["notes"]))
        self.assertNotIn("stage", [q["key"] for q in plan("update_fail", None, {"stage": "verify"}, False)["questions"]])

    def test_rt_feedback_changes_verification_without_fabricating_signatures(self):
        snap = _snapshot("raytracing_error_signature")
        variants = {}
        for answer in ("fixed", "still", "untested"):
            triage, actions = _run(snap, "crash_rt", {"rt_toggle": answer})
            hyp = next(h for h in triage["hypotheses"] if h["id"] == "raytracing_path")
            self.assertEqual(["rt_signature"], hyp["matched_evidence"])
            self.assertFalse(any(q["key"] == "rt_toggle" for q in triage["questions"]))
            self.assertEqual("quality_tier_adjust" in actions, answer == "untested")
            variants[answer] = hyp
        self.assertLess(variants["still"]["score"], variants["untested"]["score"])
        self.assertGreater(variants["fixed"]["score"], variants["untested"]["score"])
        self.assertEqual(3, len({str(h["verification"]) for h in variants.values()}))
        for answer in ("fixed", "still"):
            self.assertNotIn("临时关闭光线追踪", str(variants[answer]["verification"]))
        triage, actions = _run({}, "crash_rt", {"rt_toggle": "fixed"})
        self.assertFalse(triage["evidence_flags"]["rt_signature"])
        self.assertFalse(actions)


class TestCandidateGates(unittest.TestCase):
    def test_running_overlay_and_large_cache_are_context_only(self):
        snap = {"processes": {"items": [{"category": "RTSS", "feature": "overlay", "state": "running"}]},
                "shader_caches": [{"exists": True, "file_count": 100, "total_gb": 20}]}
        for branch in ("crash_in_play", "launch_fail", "crash_on_exit", "performance"):
            with self.subTest(branch=branch):
                triage, actions = _run(snap, branch)
                self.assertTrue(triage["evidence_flags"]["overlay_running"])
                self.assertIsNone(triage["leading_hypothesis"])
                self.assertFalse(any(h["matched_evidence"] for h in triage["hypotheses"]))
                self.assertEqual([], triage["actions_planned"])
                self.assertFalse(actions)

    def test_no_action_for_empty_evidence_in_each_branch(self):
        for branch in BRANCH_KEYS:
            with self.subTest(branch=branch):
                triage, actions = _run({}, branch)
                self.assertEqual([], triage["actions_planned"])
                self.assertFalse(actions)
                self.assertTrue(all(h["confidence"] == "low" for h in triage["hypotheses"]))
                self.assertFalse(build_restart_gate(actions.values())["restart_required"])

    def test_prior_flags_and_unrelated_inputs_cannot_trigger_changes(self):
        triage = {"actions_planned": ["driver_install", "runtime_install", "cache_clean", "sfc_verify",
                                        "version_check", "resource_manage", "quality_tier_adjust"],
                  "evidence_flags": {"gpu_signature": True, "vram_over": True, "missing_runtime": True}}
        snap = {"quality_budget": {"official_tier_label": "极致档"},
                "gpu": {"adapters": [{"gpu_kind": "discrete", "name": "RTX 5070", "vendor": "NVIDIA"}]},
                "crash_evidence": {"official_issue_matches": [{"status": "fixed_in_version_notes"}]},
                "gpu_usage": {"contention_detected": False, "background_consumers": [{"process": "test"}]}}
        for data in (triage, None):
            self.assertEqual([], build_actions(snap, data)["items"])

    def test_only_measured_overrun_or_rt_can_trigger_quality(self):
        for basis, ratio, expected in [("local_budget", .9, False), ("local_budget", 1, False),
                                       ("insufficient", 1.25, False), ("local_budget", 1.25, True)]:
            snap = {"quality_budget": {"official_tier_label": "极致档", "budget_basis": basis,
                    "over_budget_ratio": ratio, "budget_mb": 1000, "peak_used_mb": ratio * 1000}}
            triage, actions = _run(snap, "crash_in_play")
            self.assertEqual(expected, triage["evidence_flags"]["vram_over"])
            self.assertEqual(expected, "quality_tier_adjust" in actions)
            self.assertEqual(expected, bool(build_actions(snap, None)["items"]))
        snap["quality_budget"]["peak_used_mb"] = 500
        self.assertFalse(_run(snap)[1])

    def test_driver_requires_matching_discrete_vendor_and_evidence(self):
        snap = _snapshot("dxgi_device_removed")
        for kind, vendor, name, domain in [
            ("integrated", "Intel", "Intel UHD", None), ("virtual_remote", "NVIDIA", "Virtual", None),
            ("basic_display", "AMD", "Basic Display", None), ("discrete", "unknown", "Unknown", None),
            ("discrete", "AMD", "NVIDIA RTX 4060", None),
            ("discrete", "AMD", "Radeon RX 6600", "amd.com"),
            ("discrete", "Intel", "Intel Arc A750", "intel.cn"),
        ]:
            with self.subTest(name=name):
                snap["gpu"] = {"adapters": [{"gpu_kind": kind, "vendor": vendor, "name": name}]}
                triage, actions = _run(snap)
                self.assertEqual(bool(domain), "driver_install" in triage["actions_planned"])
                self.assertEqual(bool(domain), "driver_install" in actions)
                if domain:
                    self.assertIn(domain, actions["driver_install"]["gui"]["url"])
        for key in ("aggregates", "rhi_summary"):
            snap["crash_evidence"]["crash_context_insights"] = {key: {"multi_driver_recurrence": True}}
            triage, actions = _run(snap)
            self.assertNotIn("driver_install", actions)
            self.assertNotIn("driver_install", triage["actions_planned"])
            self.assertIn("多个驱动版本", str(triage["notes"]))

    def test_policy_review_targets_only_reported_key(self):
        for key, value, unrelated in [("TdrLevel", 0, "TdrDelay"), ("TdrDelay", 1, "TdrLevel")]:
            policy = build_system_policy({}, tdr_reader=lambda: {"values": {key: value}})
            _, actions = _run({"system_policy": policy})
            review = actions["tdr_restore_default"]
            self.assertIn(key, str(review))
            self.assertNotIn(unrelated, str(review))
            self.assertIsNone(review["argv"])
            self.assertFalse(review["auto_restart"])

    def test_mismatched_historical_gpu_does_not_select_a_driver(self):
        snap = _snapshot("dxgi_device_removed")
        snap["gpu"] = {"adapters": [{"gpu_kind": "discrete", "vendor": "NVIDIA", "name": "NVIDIA GeForce RTX 5070"}]}
        snap["crash_evidence"]["adapter_runtime_info"] = {"name": "Intel UHD Graphics 770"}
        self.assertNotIn("driver_install", _run(snap)[1])
        snap["crash_evidence"]["adapter_runtime_info"] = {"name": "RTX 5070"}
        self.assertIn("driver_install", _run(snap)[1])

    def test_incomplete_probe_is_not_evidence_even_with_residual_fields(self):
        snap = {
            "runtime_libs": {"available": False, "missing_critical": [{"name": "dxgi.dll", "arch": "x86"}]},
            "system_policy": {"available": False, "findings": [{"code": "tdr_detection_disabled"}]},
            "gpu_usage": {"available": False, "contention_detected": True, "background_consumers": [{"process": "test"}]},
        }
        self.assertFalse(_run(snap)[1])

    def test_runtime_and_system_dll_are_different_components(self):
        snap = {"runtime_libs": {"vc_runtime": {"x64": {"status": "ok"}},
                                  "missing_critical": [{"name": "dxgi.dll", "arch": "x86"}]}}
        _, actions = _run(snap, "launch_fail")
        self.assertNotIn("runtime_install", actions)
        self.assertEqual(["sfc", "/verifyonly"], actions["sfc_scan"]["argv"])
        self.assertIn("dxgi.dll", actions["sfc_scan"]["why"])
        self.assertIn("x86", actions["sfc_scan"]["why"])
        for arch, other in [("x86", "x64"), ("x64", "x86")]:
            snap = {"runtime_libs": {"vc_runtime": {arch: {"status": "not_installed"}, other: {"status": "unknown"}}}}
            _, actions = _run(snap)
            self.assertNotIn("sfc_scan", actions)
            runtime = actions["runtime_install"]
            self.assertIn(arch, runtime["why"])
            self.assertNotIn(other, runtime["why"])
            self.assertNotIn("/quiet", str(runtime))
            self.assertIsNone(runtime["argv"])
            self.assertIn("learn.microsoft.com", runtime["gui"]["url"])
        self.assertFalse(_run(_snapshot("status_invalid_image_format_c000007b"), "launch_fail")[1])

    def test_pak_corruption_does_not_trigger_shader_clean(self):
        snap = _snapshot("pak_iostore_corruption")
        snap["game_discovery"] = {"install_dir": "D:/Games/InfinityNikki"}
        _, actions = _run(snap, "crash_scene")
        self.assertEqual({"launcher_repair"}, set(actions))
        snap["game_discovery"]["source"] = "steam"
        self.assertIn("Steam 库", str(_run(snap, "crash_scene")[1]["launcher_repair"]))
        _, actions = _run(_snapshot("shader_compile_failure"), "crash_scene")
        self.assertEqual(["python", "-B", "scripts/clean_cache.py", "plan", "--targets", "DirectX:D3DSCache"],
                         actions["cache_clean"]["argv"])
        self.assertEqual(actions["cache_clean"]["argv"], actions["cache_clean"]["dry_run"])

    def test_reboot_hint_is_not_execution_history(self):
        gate = build_restart_gate([{"id": "driver_install", "restart_required": True}])
        payload = gate["pending_reboot_payload"]
        self.assertTrue(gate["restart_required"])
        self.assertFalse(payload["pending"])
        self.assertNotIn("已更新", payload["reason"])
        self.assertIn("若", payload["reason"])
        self.assertTrue(build_restart_gate([], 3010)["pending_reboot_payload"]["pending"])
        self.assertIn("1641", build_restart_gate([], 1641)["pending_reboot_payload"]["reason"])


if __name__ == "__main__":
    unittest.main()
