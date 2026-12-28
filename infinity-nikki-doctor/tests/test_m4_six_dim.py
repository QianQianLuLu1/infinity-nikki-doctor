"""M4/T8 sixth dimension: frozen five-dimension baseline + system_policy behaviour.

The five 0.3.0 dimension scores are locked to values captured on the pre-change code, so the
sixth dimension can be added without silently shifting any existing judgement.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts.parse_blame_ranker import classify_crash_dimensions
from scripts.parse_signature_rules import CATEGORY_LABELS, CATEGORY_ORDER, RULES

FIVE = ("gpu_crash", "cache_corruption", "resource_exhaustion", "init_failure", "scene_or_version_issue")
# Captured on v0.3.0 code before the sixth dimension was introduced.
BASELINE_SCORES = {
    "gpu_crash": 72,
    "cache_corruption": 52,
    "resource_exhaustion": 74,
    "init_failure": 53,
    "scene_or_version_issue": 54,
}


def _sig(rule_id, category, weight, count, sources, corr=True):
    return {
        "rule_id": rule_id,
        "category": category,
        "title": rule_id,
        "weight": weight,
        "total_count": count,
        "corroborated": corr,
        "source_types": sources,
    }


def baseline_snapshot() -> dict:
    return {
        "crash_evidence": {
            "evidence_available": True,
            "signatures": [
                _sig("dxgi_device_removed", "gpu_crash", 32, 2, ["ue_log", "wer"]),
                _sig("shader_compile_failure", "cache_corruption", 26, 1, ["ue_log"], corr=False),
                _sig("out_of_memory_explicit", "resource_exhaustion", 30, 3, ["ue_log", "crash_context"]),
                _sig("dll_not_found_or_missing_runtime", "init_failure", 28, 1, ["wer"], corr=False),
                _sig("raytracing_error_signature", "scene_or_version_issue", 32, 1, ["ue_log"], corr=False),
            ],
            "symptom_hints_matched": [{"tag": "device_removed_text"}, {"tag": "loading_percent"}],
            "official_issue_matches": [],
            "sources_summary": {"event_log": {"kernel_power_41_count": 0}},
        },
        "system": {"pagefile": {"policy": "auto"}},
        "storage": {"meets_60gb_recommendation": True},
    }


class TestFiveDimensionBaseline(unittest.TestCase):
    def test_existing_five_scores_unchanged(self):
        res = classify_crash_dimensions(baseline_snapshot())
        got = {k: res["dimensions"][k]["score"] for k in FIVE}
        self.assertEqual(got, BASELINE_SCORES)
        self.assertEqual(res["leading_dimension"], "resource_exhaustion")
        self.assertEqual(res["classification_status"], "classified")

    def test_five_dimensions_remain_first_in_order(self):
        res = classify_crash_dimensions(baseline_snapshot())
        self.assertEqual(tuple(res["dimension_order"][:5]), FIVE)

    def test_empty_snapshot_still_insufficient(self):
        res = classify_crash_dimensions({})
        self.assertIsNone(res["leading_dimension"])
        self.assertIn("static_env_only", res["basis_note"])
        self.assertTrue(all(res["dimensions"][k]["score"] == 0 for k in FIVE))


class TestSixthDimension(unittest.TestCase):
    def test_system_policy_dimension_declared(self):
        self.assertIn("system_policy", CATEGORY_ORDER)
        self.assertIn("system_policy", CATEGORY_LABELS)
        self.assertEqual(len(CATEGORY_ORDER), 6)

    def test_no_policy_evidence_scores_zero(self):
        res = classify_crash_dimensions(baseline_snapshot())
        self.assertEqual(res["dimensions"]["system_policy"]["score"], 0)
        self.assertEqual(res["dimensions"]["system_policy"]["level"], "none")

    def test_high_severity_finding_crosses_threshold(self):
        snap = baseline_snapshot()
        snap["system_policy"] = {
            "findings": [
                {"code": "tdr_delay_too_low", "label": "TDR 超时阈值被调低到 2 秒", "severity": "high"},
            ]
        }
        res = classify_crash_dimensions(snap)
        dim = res["dimensions"]["system_policy"]
        self.assertGreaterEqual(dim["score"], 40)
        self.assertIn("tdr_delay_too_low", " ".join(dim["matched_signals"]))

    def test_policy_only_snapshot_classifies_when_no_crash_signature(self):
        snap = {"system_policy": {"findings": [
            {"code": "tdr_delay_too_low", "label": "TDR 阈值过低", "severity": "high"},
        ]}}
        res = classify_crash_dimensions(snap)
        self.assertEqual(res["leading_dimension"], "system_policy")
        self.assertEqual(res["classification_status"], "classified")

    def test_engine_ini_override_adds_partial_points(self):
        snap = {"game_config": {"user_engine_ini": {"exists": True, "overridden_keys": ["r.X", "r.Y"]}}}
        res = classify_crash_dimensions(snap)
        dim = res["dimensions"]["system_policy"]
        self.assertGreater(dim["score"], 0)
        self.assertLess(dim["score"], 40, "单一 Engine.ini 覆盖不应单独定维")

    def test_unknown_severity_ignored_and_score_capped(self):
        snap = {"system_policy": {"findings": [
            {"code": "x", "label": "未知等级", "severity": "whatever"},
            *[{"code": f"h{i}", "label": f"高优先级 {i}", "severity": "high"} for i in range(6)],
        ]}}
        res = classify_crash_dimensions(snap)
        self.assertLessEqual(res["dimensions"]["system_policy"]["score"], 100)


class TestNewSignatureRules(unittest.TestCase):
    NEW_RULES = {"engine_driver_blacklist_notice", "wrong_adapter_software_rendering"}

    def test_new_system_policy_rules_registered(self):
        by_id = {r["rule_id"]: r for r in RULES}
        for rid in self.NEW_RULES:
            self.assertIn(rid, by_id, f"缺少签名规则：{rid}")
            self.assertEqual(by_id[rid]["category"], "system_policy")
            self.assertIn(by_id[rid]["evidence_level"], ("本机证据", "技术推断"))

    def test_recorded_errors_are_local_observations(self):
        by_id = {r["rule_id"]: r for r in RULES}
        direct = {"shader_compile_failure", "pso_creation_failure", "pak_iostore_corruption",
                  "dxgi_device_removed", "out_of_memory_explicit", "crashcontext_oom_flag"}
        for rid in direct:
            self.assertEqual(by_id[rid]["evidence_level"], "本机证据", rid)
        for rid in ("login_init_failure_text", "raytracing_error_signature"):
            self.assertIsNone(by_id[rid]["source_link_key"], rid)
        self.assertLessEqual({r["evidence_level"] for r in RULES}, {"本机证据", "技术推断"})

    def test_rule_ids_unique(self):
        ids = [r["rule_id"] for r in RULES]
        self.assertEqual(len(ids), len(set(ids)))


if __name__ == "__main__":
    unittest.main()
