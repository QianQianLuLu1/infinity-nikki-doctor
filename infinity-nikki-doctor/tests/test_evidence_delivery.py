"""Cross-check player advice, support drafts and diagnostics against their evidence."""

from __future__ import annotations

import unittest

from scripts.actions_catalog import build_actions
from scripts.collect_tier_map import load_tier_map
from scripts.parse_blame_ranker import rank_top_reasons
from scripts.parse_crash_correlator import correlate_evidence
from scripts.parse_quality_budget import build_quality_budget
from scripts.report_guide_cards import build_guide_cards
from scripts.report_html_detail_views import render_runtime
from scripts.report_html_report import render_html_report
from scripts.report_i18n import tr
from scripts.report_markdown_report import _md_runtime_libs, render_markdown_report
from scripts.report_support_bundle import build_support_bundle
from scripts.run_diagnosis import build_advice_summary, load_official_links


class DeliveryTests(unittest.TestCase):
    def test_no_evidence_never_becomes_a_support_signature_or_immediate_fix(self):
        reasons = rank_top_reasons({})
        report = {"top_reasons": reasons, "actions": {"items": []},
                  "advice_summary": build_advice_summary(reasons, load_official_links())}
        self.assertIn("闪退的时间", str(report["advice_summary"]["immediate"]))
        self.assertFalse(any(card["emphasized"] for card in build_guide_cards(report)))
        report["support_bundle"] = bundle = build_support_bundle(report)
        self.assertEqual([], bundle["attachments"])
        self.assertNotIn("fallback_", str(bundle))
        self.assertNotIn("运行库在位检查", bundle["ticket_body"])
        for render in (render_html_report, render_markdown_report):
            output = render(report)
            self.assertIn(bundle["ticket_title"], output)
            self.assertIn("未找到能解释本次问题的报错", output)
            self.assertNotIn("可先关闭光线追踪", output)
            self.assertNotIn("优先使用《无限暖暖》官方启动器", output)

    def test_ticket_reports_only_observed_signatures_checks_and_optional_files(self):
        report = {
            "triage": {"answers": {"rt_toggle": "still"}},
            "top_reasons": [{"rule_id": "fallback_raytracing"}],
            "redaction": {"applied": True},
            "runtime_libs": {"available": True},
            "system_policy": {"available": False},
            "probes": [{"name": "runtime_libraries", "status": "skipped"},
                       {"name": "system_policy", "status": "ok"},
                       {"name": "crash_context_parse", "status": "ok"}],
            "crash_evidence": {
                "signatures": [{"rule_id": "dxgi_device_removed", "total_count": 1}],
                "sources_summary": {"crash_contexts": {"context_count": 1}},
                "dumps_metadata": {"count": 2},
            },
        }
        draft = build_support_bundle(report)
        body = draft["ticket_body"]
        self.assertIn("DXGI_ERROR_DEVICE_REMOVED", draft["ticket_title"])
        self.assertIn("读取崩溃记录", body)
        self.assertIn("关闭光线追踪后仍然闪退", body)
        for word in ("系统策略只读检查", "运行库在位检查", "fallback_", "已安装"):
            self.assertNotIn(word, body)
        labels = str([att["label"] for att in draft["attachments"]])
        for word in ("诊断报告", "CrashContext", ".dmp"):
            self.assertIn(word, labels)
        self.assertNotIn("游戏日志", labels)

    def test_rt_feedback_is_consistent_across_advice_cards_and_ticket(self):
        sig = {"rule_id": "raytracing_error_signature", "total_count": 1}
        for toggle, phrase in (("fixed", "暂未复现"), ("still", "仍闪退"), ("untested", "关闭")):
            with self.subTest(toggle=toggle):
                snap = {"triage": {"answers": {"rt_toggle": toggle}}, "crash_evidence": {"signatures": [sig]}}
                reasons = rank_top_reasons(snap)
                card = next(c for c in build_guide_cards(snap) if c["card_id"] == "raytracing_toggle_check")
                self.assertIn(phrase, str(reasons[0]["actions"]))
                self.assertIn(phrase, str(card))
                self.assertNotIn("fallback_raytracing", str(reasons))
                if toggle != "untested":
                    self.assertNotIn("切换为关闭", str(card))
                    self.assertIn("关闭光线追踪后", build_support_bundle(snap)["ticket_body"])

    def test_unknown_components_do_not_become_uninstalled(self):
        rt = {"vc_runtime": {"x86": {"installed": False, "status": "unknown"}}}
        for lang in ("zh-CN", "en"):
            for render in (render_runtime, _md_runtime_libs):
                out = str(render({"runtime_libs": rt}, lang))
                self.assertIn(tr(lang, "common.unknown"), out)
                self.assertNotIn(tr(lang, "common.not_installed"), out)

    def test_budget_is_not_transferred_from_an_old_gpu(self):
        snap = {"gpu": {"adapters": [{"name": "RTX 5070", "gpu_kind": "discrete"}]},
                "crash_evidence": {"adapter_runtime_info": {"name": "RTX 3060"},
                                   "memory_budget": {"local_used_mb": 9000, "local_budget_mb": 8000}}}
        qb = build_quality_budget(snap, load_tier_map())
        self.assertIsNone(qb["over_budget_ratio"])
        self.assertEqual([], qb["candidate_stability_options"])
        self.assertEqual([], build_actions({"quality_budget": qb}, None)["items"])
        self.assertEqual(9000, snap["crash_evidence"]["memory_budget"]["local_used_mb"])

    def test_compare_driver_for_the_same_device_only(self):
        cards = [{"gpu_kind": "integrated", "name": "Intel UHD", "driver_version": "30.1.2.3"},
                 {"gpu_kind": "discrete", "name": "NVIDIA GeForce RTX 4070", "driver_version": "32.0.15.6432"}]
        for name, changed in (("RTX 4070", False), ("RTX 3060", None), ("", None)):
            log = {"adapter_info": {"name": name, "driver_version_internal": "31.0.15.6432"}}
            ce = correlate_evidence(log, {}, {}, {}, {"gpu": {"adapters": cards}}, [])
            self.assertIs(changed, ce["driver_changed_since_log"])

    def test_unknown_preferences_and_pagefile_limits_are_not_findings(self):
        snap = {"gpu": {"has_discrete_gpu": True, "has_integrated_gpu": True},
                "system": {"pagefile": {"policy": "manual", "allocated_total_mb": 1024}},
                "shader_caches": [{"exists": True, "file_count": 2}]}
        reasons = rank_top_reasons(snap)
        self.assertNotIn("gpu_preference_not_explicit", str(reasons))
        self.assertNotIn("pagefile_small_manual", str(reasons))
        self.assertFalse(any(c["emphasized"] for c in build_guide_cards(dict(snap, top_reasons=reasons))))

    def test_environment_and_historical_announcements_do_not_promote_repairs(self):
        report = {
            "gpu": {"has_discrete_gpu": True, "has_integrated_gpu": True,
                    "adapters": [{"gpu_kind": "discrete", "name": "RTX 4070", "driver_age_days": 900}],
                    "user_gpu_preference": {"explicit_high_performance_found": False}},
            "runtime_libs": {"vc_runtime": {"x64": {"status": "not_installed"}}},
            "system": {"pagefile": {"policy": "disabled"}},
            "crash_evidence": {"official_issue_matches": [{"issue_id": "official_1_0_raytracing_crash"}]},
        }
        def promoted():
            return [row["card_id"] for row in build_guide_cards(report) if row["emphasized"]]
        self.assertEqual(promoted(), [])
        report["crash_evidence"]["signatures"] = [{"rule_id": "shader_compile_failure"}]
        self.assertEqual(promoted(), ["m1_safe_cache_clean_guide"])
        report["crash_evidence"]["signatures"] = [{"rule_id": "pak_iostore_corruption"}]
        self.assertEqual(promoted(), ["official_repair_integrity"])

    def test_use_effective_ram_requirement_in_ranker(self):
        snap = {"system": {"total_ram_gb": 24},
                "official_verification": {"effective_tiers": [{"ram_gb": 32}]}}
        item = rank_top_reasons(snap)[0]
        self.assertEqual("ram_below_spec", item["rule_id"])
        self.assertIn("32 GB", item["title"])


if __name__ == "__main__":
    unittest.main()
