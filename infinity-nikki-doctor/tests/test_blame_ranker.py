"""Unit tests for pure-function M0 Blame Ranker."""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT))

from scripts.collect_processes import match_overlay_processes
from scripts.parse_blame_ranker import rank_top_reasons


def healthy_snapshot() -> dict:
    return {
        "storage": {
            "meets_60gb_recommendation": True,
            "free_gb": 500.0,
            "drive": "D:",
            "media_type": "SSD",
            "path_analysis": {"is_ascii": True, "non_ascii_count": 0, "cjk_char_count": 0},
        },
        "gpu": {
            "has_discrete_gpu": True,
            "has_integrated_gpu": True,
            "only_integrated": False,
            "has_basic_display_only": False,
            "adapters": [
                {
                    "name": "NVIDIA GeForce RTX 4070",
                    "gpu_kind": "discrete",
                    "driver_version": "32.0.15.6590",
                    "driver_date": "2026-12-01",
                    "driver_age_days": 24,
                }
            ],
            "user_gpu_preference": {"explicit_high_performance_found": True},
        },
        "system": {
            "total_ram_gb": 32.0,
            "pagefile": {"policy": "auto", "allocated_total_mb": 16384, "configured_max_total_mb": None},
        },
        "processes": {"items": []},
        "shader_caches": [
            {"exists": True, "file_count": 100, "total_gb": 0.2}
        ],
        "game_layout": {"available": True},
    }


class TestBlameRanker(unittest.TestCase):
    def test_top3_sorted_and_structure(self):
        snap = healthy_snapshot()
        snap["storage"]["free_gb"] = 25.0
        snap["storage"]["meets_60gb_recommendation"] = False
        snap["system"]["total_ram_gb"] = 8
        snap["crash_evidence"] = {"signatures": [self._make_sig("dxgi_device_removed", "gpu_crash")]}

        res = rank_top_reasons(snap, top_n=3)
        self.assertEqual(len(res), 3)
        self.assertEqual([r["rank"] for r in res], [1, 2, 3])
        scores = [r["score"] for r in res]
        self.assertEqual(scores, sorted(scores, reverse=True))

        rule_ids = {r["rule_id"] for r in res}
        self.assertIn("disk_low_space", rule_ids)
        self.assertIn("ram_below_spec", rule_ids)
        self.assertIn("gpu_device_removed", rule_ids)

        allowed_levels = {"官方资料", "本机证据", "技术推断"}
        for r in res:
            self.assertIn(r["evidence_level"], allowed_levels)
            self.assertFalse(r["is_fallback_assumption"])
            self.assertIn(r["confidence"], ("high", "medium", "low"))
            self.assertIn(r["advice_tier"], ("immediate", "needs_confirmation", "official"))
            self.assertTrue(r["evidence"])
            self.assertTrue(r["actions"])

    def test_no_evidence_no_fallback(self):
        snap = healthy_snapshot()
        self.assertEqual(rank_top_reasons({}), [])
        self.assertEqual(rank_top_reasons(snap), [])
        snap["shader_caches"][0]["total_gb"] = 100
        snap["processes"] = match_overlay_processes({"processes": [
            {"ProcessName": "RTSS.exe"}, {"ProcessName": "obs64"}, {"ProcessName": "Discord.exe"},
            {"ProcessName": "other", "MainWindowTitle": "MSI Afterburner"},
        ]})
        self.assertEqual(len(snap["processes"]["items"]), 4)
        for item in snap["processes"]["items"]:
            self.assertEqual(item["evidence_level"], "本机证据")
            self.assertNotRegex(item["advice"], "关闭|退出|暂停")
        self.assertEqual(rank_top_reasons(snap, top_n=20), [])
        snap["crash_evidence"] = {"signatures": [self._make_sig("shader_compile_failure", "cache_corruption")]}
        single = rank_top_reasons(snap)
        self.assertEqual([r["rule_id"] for r in single], ["shader_pso_compile_failure"])
        self.assertIn("不能证明缓存损坏", str(single))

    def test_unrelated_logs_and_past_announcements_never_fill_gaps(self):
        snap = self._snap_with_evidence(
            [self._make_sig("dxgi_device_removed", "gpu_crash")],
            symptom_hints_matched=[{"tag": "login_init"}, {"tag": "scene_transition"}],
            official_issue_matches=[
                {"issue_id": "login", "game_version": "1.5", "status": "acknowledged_in_statement"},
                {"issue_id": "raytracing", "game_version": "1.0", "status": "fixed_in_version_notes"},
            ],
        )
        self.assertEqual([r["rule_id"] for r in rank_top_reasons(snap)], ["gpu_device_removed"])

    def test_pure_function_no_input_mutation(self):
        snap = healthy_snapshot()
        snap["system"]["pagefile"]["policy"] = "disabled"
        before = copy.deepcopy(snap)
        rank_top_reasons(snap, top_n=3)
        self.assertEqual(snap, before)

    def test_environment_details_alone_do_not_imply_a_crash(self):
        snap = healthy_snapshot()
        snap["system"]["pagefile"]["policy"] = "disabled"
        snap["storage"]["media_type"] = "HDD"
        snap["gpu"]["adapters"][0]["driver_age_days"] = 1000
        self.assertEqual(rank_top_reasons(snap), [])
        snap["gpu"]["adapters"][0]["driver_version"] = None
        self.assertEqual(rank_top_reasons(snap), [])
        snap["system"]["pagefile"] = {"policy": "manual", "configured_max_total_mb": 1024}
        self.assertEqual(rank_top_reasons(snap), [])

    def test_basic_display_adapter_high_priority(self):
        snap = healthy_snapshot()
        snap["gpu"]["has_discrete_gpu"] = False
        snap["gpu"]["has_basic_display_only"] = True
        res = rank_top_reasons(snap, top_n=3)
        self.assertEqual(res[0]["rule_id"], "gpu_basic_display_only")
        self.assertEqual(res[0]["evidence_level"], "本机证据")
        self.assertEqual(res[0]["advice_tier"], "official")

    def test_driver_version_15_6_5_199_not_overclaimed(self):
        snap = healthy_snapshot()
        # Recent driver (<730 days) must NOT trigger stale driver rule merely because 4 numbers look like version.
        snap["gpu"]["adapters"][0]["driver_age_days"] = 31
        res = rank_top_reasons(snap, top_n=3)
        self.assertNotIn("driver_very_old", {r["rule_id"] for r in res})

    # ---------------------- M2 crash-evidence ranking & dimension tests ----------------------

    @staticmethod
    def _make_sig(rule_id: str, category: str, weight: int = 40, count: int = 1,
                  sources: list[str] | None = None, title: str | None = None) -> dict:
        st = sources or ["ue_log"]
        corr = len(st) >= 2 or count >= 3
        return {
            "rule_id": rule_id,
            "category": category,
            "title": title or f"测试签名 {rule_id}",
            "evidence_level": "本机证据",
            "weight": weight,
            "total_count": count,
            "source_types": st,
            "corroborated": corr,
            "first_seen_utc": "2026-12-24T10:00:00+00:00",
            "last_seen_utc": "2026-12-24T10:05:00+00:00",
            "excerpts": [f"LogWindows: Error: {rule_id} excerpt"],
        }

    def _snap_with_evidence(self, sigs: list[dict] | None = None, **extra_ce) -> dict:
        snap = healthy_snapshot()
        sigs = sigs or []
        ce = {
            "evidence_available": len(sigs) > 0,
            "corroborated_signature_count": sum(1 for s in sigs if s.get("corroborated")),
            "signatures": sigs,
            "sources_summary": {"ue_logs": {"available": True, "files_scanned": 1}},
            "official_issue_matches": [],
            "symptom_hints_matched": [],
            "driver_changed_since_log": None,
            "crash_context_insights": None,
            "vram_over_subscription": None,
        }
        ce.update(extra_ce)
        snap["crash_evidence"] = ce
        return snap

    def test_m2_gpu_device_removed_rule_and_overlay_cross_ref(self):
        sig = self._make_sig("dxgi_device_removed", "gpu_crash", weight=40, count=3, sources=["ue_log", "crash_context"])
        snap = self._snap_with_evidence([sig])
        snap["processes"]["items"] = [
            {"key": "rtss", "category": "硬件监控叠加层（RTSS）", "weight_tier": "high", "instance_count": 1, "advice": "退出 RTSS"}
        ]
        res = rank_top_reasons(snap, top_n=3)
        self.assertEqual(res[0]["rule_id"], "gpu_device_removed")
        self.assertEqual(res[0]["primary_category"], "gpu_crash")
        self.assertEqual(res[0]["confidence"], "high")
        self.assertEqual(res[0]["evidence_level"], "本机证据")
        self.assertEqual(res[0]["score"], 96)  # 78 + 12 corroborated + 6 count>=3
        self.assertFalse(res[0]["is_fallback_assumption"])
        joined = " ".join(res[0]["evidence"] + res[0]["actions"])
        self.assertIn("RTSS", joined)
        self.assertNotIn("退出 RTSS", joined)
        self.assertEqual(len(res), 1)

        # Single-source uncorroborated -> medium confidence, base 78.
        sig_single = self._make_sig("dxgi_device_removed", "gpu_crash", count=1, sources=["ue_log"])
        res_single = rank_top_reasons(self._snap_with_evidence([sig_single]), top_n=3)
        item = next(r for r in res_single if r["rule_id"] == "gpu_device_removed")
        self.assertEqual(item["score"], 78)
        self.assertEqual(item["confidence"], "medium")

    def test_m2_specific_rules_trigger_conditions_and_scores(self):
        from scripts.parse_blame_ranker import classify_crash_dimensions

        # Hung vs Reset
        r_hung = rank_top_reasons(self._snap_with_evidence([self._make_sig("dxgi_device_hung", "gpu_crash", 36, 1, ["ue_log"])]), top_n=3)
        self.assertEqual(r_hung[0]["rule_id"], "gpu_device_hung_or_reset")
        self.assertEqual(r_hung[0]["score"], 76)
        self.assertEqual(r_hung[0]["primary_category"], "gpu_crash")

        r_reset = rank_top_reasons(self._snap_with_evidence([self._make_sig("dxgi_device_reset", "gpu_crash", 32, 1, ["ue_log"])]), top_n=3)
        self.assertEqual(r_reset[0]["rule_id"], "gpu_device_hung_or_reset")
        self.assertEqual(r_reset[0]["score"], 72)
        self.assertIn("并发", " ".join(r_reset[0]["actions"]) + " ".join(r_reset[0]["evidence"]))

        # Pak corruption -> official launcher / Steam verify, never self-hash
        r_pak = rank_top_reasons(self._snap_with_evidence([self._make_sig("pak_iostore_corruption", "cache_corruption", 38, 1, ["ue_log"])]), top_n=3)
        self.assertEqual(r_pak[0]["rule_id"], "pak_io_corruption")
        self.assertEqual(r_pak[0]["score"], 84)
        self.assertEqual(r_pak[0]["evidence_level"], "本机证据")
        self.assertEqual(r_pak[0]["primary_category"], "cache_corruption")
        self.assertIn("Steam", " ".join(r_pak[0]["actions"]))

        # Preserve the actual shader failure without asserting a damaged cache.
        r_sh = rank_top_reasons(self._snap_with_evidence([self._make_sig("shader_compile_failure", "cache_corruption", 34, 1, ["ue_log"])]), top_n=3)
        self.assertEqual(r_sh[0]["rule_id"], "shader_pso_compile_failure")
        self.assertEqual(r_sh[0]["score"], 72)
        self.assertEqual(r_sh[0]["evidence_level"], "本机证据")
        acts_sh = " ".join(r_sh[0]["actions"])
        self.assertIn("再次确认", acts_sh)
        self.assertIn("备份", acts_sh)
        self.assertNotIn("CLEAN-", acts_sh)
        self.assertIn("PaperBin", acts_sh)
        self.assertIn("PSOVersion.ini", acts_sh)

        # Explicit OOM + pagefile disabled -> resource_exhaustion dominates, +8 cross bonus
        snap_oom = self._snap_with_evidence([self._make_sig("out_of_memory_explicit", "resource_exhaustion", 40, 2, ["ue_log"])])
        snap_oom["system"]["pagefile"]["policy"] = "disabled"
        r_oom = rank_top_reasons(snap_oom, top_n=3)
        self.assertEqual(r_oom[0]["rule_id"], "oom_memory_pressure")
        self.assertEqual(r_oom[0]["score"], 92)  # 84 + 8
        self.assertEqual(r_oom[0]["primary_category"], "resource_exhaustion")
        self.assertEqual(r_oom[0]["evidence_level"], "本机证据")
        cls_oom = classify_crash_dimensions(snap_oom)
        self.assertEqual(cls_oom["leading_dimension"], "resource_exhaustion")

        # VRAM over-subscription without explicit OOM -> 76 & 技术推断
        snap_vram = self._snap_with_evidence([], vram_over_subscription=True)
        r_vram = rank_top_reasons(snap_vram, top_n=3)
        item_v = next(r for r in r_vram if r["rule_id"] == "oom_memory_pressure")
        self.assertEqual(item_v["score"], 76)
        self.assertEqual(item_v["evidence_level"], "技术推断")

        # Runtime DLL / 0xc000007b -> local finding, VC++ official link & anti-third-party DLL warning
        r_dll = rank_top_reasons(self._snap_with_evidence([
            self._make_sig("status_invalid_image_format_c000007b", "init_failure", 40, 1, ["event_log"]),
        ]), top_n=3)
        self.assertEqual(r_dll[0]["rule_id"], "runtime_dll_image_failure")
        self.assertEqual(r_dll[0]["score"], 84)
        self.assertEqual(r_dll[0]["evidence_level"], "本机证据")
        self.assertEqual(r_dll[0]["primary_category"], "init_failure")
        acts_dll = " ".join(r_dll[0]["actions"])
        self.assertIn("latest-supported-vc-redist", acts_dll)
        self.assertIn("第三方", acts_dll)

        # Login init failure signature -> login_or_client_init_failure, avoid blind cache cleaning
        r_login = rank_top_reasons(self._snap_with_evidence([
            self._make_sig("login_init_failure_text", "init_failure", 30, 2, ["ue_log"]),
        ]), top_n=3)
        self.assertEqual(r_login[0]["rule_id"], "login_or_client_init_failure")
        self.assertEqual(r_login[0]["primary_category"], "init_failure")
        self.assertIn("不建议盲目清理着色器缓存", " ".join(r_login[0]["actions"]))

        # A real ray-tracing failure stays distinct from a historical fix.
        snap_rt = self._snap_with_evidence([self._make_sig("raytracing_error_signature", "scene_or_version_issue", 32, 1, ["ue_log"])])
        snap_rt["crash_evidence"]["official_issue_matches"] = [
            {"issue_id": "official_1_0_raytracing_crash", "title": "1.0光追闪退", "status": "fixed_in_version_notes", "fixed_in_version": "1.0"}
        ]
        r_rt = rank_top_reasons(snap_rt, top_n=3)
        self.assertEqual(r_rt[0]["rule_id"], "raytracing_or_known_scene_issue")
        self.assertEqual(r_rt[0]["score"], 78)
        self.assertEqual(r_rt[0]["primary_category"], "scene_or_version_issue")
        self.assertNotIn("已修复", str(r_rt))
        self.assertEqual(r_rt[0]["evidence_level"], "本机证据")
        for phrase in ("PSOVersion.ini", "只关闭光追", "同一场景", "光影效果", "恢复原值"):
            self.assertIn(phrase, str(r_rt[0]["actions"]))

        # Negative condition: without matching evidence, M2 rules do NOT fire (and M0 behavior preserved).
        r_none = rank_top_reasons(healthy_snapshot(), top_n=20)
        m2_rule_ids = {
            "gpu_device_removed", "gpu_device_hung_or_reset", "pak_io_corruption", "shader_pso_compile_failure",
            "oom_memory_pressure", "runtime_dll_image_failure", "login_or_client_init_failure", "raytracing_or_known_scene_issue",
        }
        self.assertFalse(m2_rule_ids.intersection({r["rule_id"] for r in r_none}))
        for r in r_none:
            self.assertIn("primary_category", r)

    def test_classify_four_way_discrimination_kp41_and_static_env_only(self):
        from scripts.parse_blame_ranker import classify_crash_dimensions

        # 1. DEVICE_REMOVED -> gpu_crash highest & Top-3 first gpu_device_removed
        s1 = self._snap_with_evidence([self._make_sig("dxgi_device_removed", "gpu_crash", 40, 1, ["ue_log"])])
        c1 = classify_crash_dimensions(s1)
        self.assertEqual(c1["leading_dimension"], "gpu_crash")
        self.assertEqual(c1["classification_status"], "classified")
        for k in ("cache_corruption", "resource_exhaustion", "init_failure", "scene_or_version_issue"):
            self.assertGreater(c1["dimensions"]["gpu_crash"]["score"], c1["dimensions"][k]["score"])
        self.assertEqual(rank_top_reasons(s1, top_n=3)[0]["rule_id"], "gpu_device_removed")

        # 2. Shader compile + PSO failure -> cache_corruption highest
        s2 = self._snap_with_evidence([
            self._make_sig("shader_compile_failure", "cache_corruption", 34, 2, ["ue_log"]),
            self._make_sig("pso_creation_failure", "cache_corruption", 32, 1, ["ue_log"]),
        ])
        c2 = classify_crash_dimensions(s2)
        self.assertEqual(c2["leading_dimension"], "cache_corruption")
        self.assertEqual(c2["classification_status"], "classified")
        self.assertEqual(rank_top_reasons(s2, top_n=3)[0]["rule_id"], "shader_pso_compile_failure")

        # 3. Out of memory + pagefile disabled -> resource_exhaustion highest
        s3 = self._snap_with_evidence([self._make_sig("out_of_memory_explicit", "resource_exhaustion", 40, 1, ["ue_log"])])
        s3["system"]["pagefile"]["policy"] = "disabled"
        c3 = classify_crash_dimensions(s3)
        self.assertEqual(c3["leading_dimension"], "resource_exhaustion")
        self.assertEqual(c3["classification_status"], "classified")
        self.assertEqual(rank_top_reasons(s3, top_n=3)[0]["rule_id"], "oom_memory_pressure")

        # 4. 0xc000007b + missing VCRUNTIME140_1.dll -> init_failure highest, significant margin
        s4 = self._snap_with_evidence([
            self._make_sig("status_invalid_image_format_c000007b", "init_failure", 40, 1, ["event_log"]),
            self._make_sig("dll_not_found_or_missing_runtime", "init_failure", 36, 1, ["wer"]),
        ])
        c4 = classify_crash_dimensions(s4)
        self.assertEqual(c4["leading_dimension"], "init_failure")
        self.assertEqual(c4["classification_status"], "classified")
        self.assertGreaterEqual(c4["dimensions"]["init_failure"]["score"], 90)
        for k in ("gpu_crash", "cache_corruption", "resource_exhaustion", "scene_or_version_issue"):
            self.assertEqual(c4["dimensions"][k]["score"], 0)
        self.assertEqual(rank_top_reasons(s4, top_n=3)[0]["rule_id"], "runtime_dll_image_failure")

        # 5. Kernel-Power 41 alone -> insufficient_evidence, leading None, gpu_crash not claimed
        s_kp = self._snap_with_evidence([], kernel_power_41_count=3)
        s_kp["crash_evidence"]["sources_summary"]["event_log"] = {"kernel_power_41_count": 3, "query_ok": True}
        s_kp["crash_evidence"]["evidence_available"] = False
        ck = classify_crash_dimensions(s_kp)
        self.assertIsNone(ck["leading_dimension"])
        self.assertEqual(ck["classification_status"], "insufficient_evidence")
        self.assertIn("static_env_only", ck["basis_note"])
        self.assertEqual(ck["dimensions"]["gpu_crash"]["score"], 0)
        self.assertIn("Kernel-Power 41", ck["basis_note"])

        # 6. No crash evidence (healthy static environment) -> insufficient_evidence & static_env_only
        ch = classify_crash_dimensions(healthy_snapshot())
        self.assertIsNone(ch["leading_dimension"])
        self.assertEqual(ch["classification_status"], "insufficient_evidence")
        self.assertIn("static_env_only", ch["basis_note"])

        # 7. Symptom hint alone (small tag assist <40) cannot fake a classification
        s_hint = self._snap_with_evidence([], symptom_hints_matched=[{"tag": "raytracing", "label": "光追"}, {"tag": "specific_level", "label": "关卡"}])
        s_hint["crash_evidence"]["evidence_available"] = False
        chi = classify_crash_dimensions(s_hint)
        self.assertLess(chi["dimensions"]["scene_or_version_issue"]["score"], 40)
        self.assertIsNone(chi["leading_dimension"])
        self.assertEqual(chi["classification_status"], "insufficient_evidence")

        # 8. All dimension levels valid and pure function (deepcopy equality)
        for snap in (s1, s2, s3, s4, s_kp):
            before = copy.deepcopy(snap)
            out = classify_crash_dimensions(snap)
            self.assertEqual(snap, before)
            for k in ("gpu_crash", "cache_corruption", "resource_exhaustion", "init_failure", "scene_or_version_issue"):
                self.assertIn(k, out["dimensions"])
                self.assertIn(out["dimensions"][k]["level"], ("none", "low", "medium", "high"))
                self.assertTrue(0 <= out["dimensions"][k]["score"] <= 100)


if __name__ == "__main__":
    unittest.main()
