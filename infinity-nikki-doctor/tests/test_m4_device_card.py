"""Tests for the M4 device card and VRAM budget comparison (T19/T20).

Covers the three required scenario classes:
    1. clean machine / no evidence  -> `insufficient`, no fabricated ratio
    2. machine with evidence        -> concrete tier + concrete setting adjustments
    3. boundary / degraded input    -> missing game, integrated-only GPU, low-end gating
"""

from __future__ import annotations

import unittest

from scripts.collect_tier_map import load_tier_map
from scripts.parse_quality_budget import build_quality_budget, tier_by_vram, tier_from_settings
from scripts.report_device_card import build_device_card

_TIER_MAP = load_tier_map()

_ALL_ULTRA = {
    "sg.ShadowQuality": "3",
    "sg.ReflectionQuality": "3",
    "sg.GlobalIlluminationQuality": "3",
    "sg.TextureQuality": "3",
    "sg.EffectsQuality": "3",
    "sg.ViewDistanceQuality": "3",
    "sg.AntiAliasingQuality": "3",
    "sg.FoliageQuality": "3",
    "sg.ShadingQuality": "3",
}


def _report(
    vram_mb: int | None = None,
    used_mb: int | None = None,
    budget_mb: int | None = None,
    settings: dict | None = None,
    signatures: list | None = None,
) -> dict:
    return {
        "system": {"os_caption": "Microsoft Windows 11", "os_build": "26100", "total_ram_gb": 32.0},
        "cpu": {"name": "Intel Core i5-12400F", "cores": 6, "logical": 12},
        "gpu": {
            "adapters": [{"name": "NVIDIA GeForce RTX 3060", "gpu_kind": "discrete"}],
            "has_discrete_gpu": True,
            "only_integrated": False,
        },
        "storage": {"free_gb": 148.0, "media_type": "SSD", "meets_60gb_recommendation": True},
        "game_discovery": {"found": True, "install_dir": "D:/Games/InfinityNikki"},
        "game_config": {"user_settings": {"values": settings or {}}},
        "crash_evidence": {
            "adapter_runtime_info": {"dedicated_vram_mb": vram_mb},
            "memory_budget": {"local_used_mb": used_mb, "local_budget_mb": budget_mb},
            "signatures": signatures or [],
        },
    }


class QualityBudgetTests(unittest.TestCase):
    def test_vram_trial_uses_the_reported_rt_result(self) -> None:
        for answer, marker in (("fixed", "好转"), ("still", "贴图质量降低一档")):
            report = _report(vram_mb=8192, used_mb=9000, budget_mb=7000, settings=_ALL_ULTRA)
            report["triage"] = {"answers": {"rt_toggle": answer}}
            budget = build_quality_budget(report, _TIER_MAP)
            steps = budget["candidate_stability_options"]
            self.assertIn(marker, steps[0]["detail"])
            self.assertNotIn("先关闭光线追踪", str(steps))
            self.assertTrue(steps[0]["rollback"])
            if answer == "fixed":
                self.assertEqual([], budget["suggested_downgrade"])
                self.assertEqual(1, len(steps))
            else:
                self.assertEqual(1, len(steps))
                self.assertEqual("texture", steps[0]["kind"])

    def test_reference_models_cannot_confuse_vram_and_mobile_variants(self) -> None:
        for name, vram_mb in (("GTX 1060 3GB", None), ("RX 580 4GB", None),
                              ("GTX 1060", 3072), ("RX 580", None), ("RTX 3060 Laptop GPU", None),
                              ("RTX 3060 Ti", None)):
            with self.subTest(name=name):
                report = _report(vram_mb=vram_mb)
                report["gpu"]["adapters"][0]["name"] = name
                qb = build_quality_budget(report, _TIER_MAP)
                self.assertNotEqual("官方确认", qb["gpu_tier_match"]["evidence_level"])
                rows = {r["item"]: r for r in build_device_card(report, qb, _TIER_MAP)["spec_rows"]}
                self.assertNotEqual("满足", rows["显卡"]["verdict"])
        for name, vram_mb in (("GTX 1060", 6144), ("RX 580 8GB", None), ("Intel(R) Arc(TM) A380", None)):
            report = _report(vram_mb=vram_mb)
            report["gpu"]["adapters"][0]["name"] = name
            qb = build_quality_budget(report, _TIER_MAP)
            self.assertEqual("官方确认", qb["gpu_tier_match"]["evidence_level"], name)
            self.assertEqual("balanced", qb["official_tier"])

    def test_intermediate_model_does_not_claim_higher_tier_as_confirmed(self) -> None:
        report = _report()
        report["gpu"]["adapters"][0]["name"] = "GTX 1660"
        qb = build_quality_budget(report, _TIER_MAP)
        self.assertNotIn("高于/符合", qb["reason"])
        self.assertEqual("技术推断", qb["evidence_level"])
        rows = {r["item"]: r for r in build_device_card(report, qb, _TIER_MAP)["spec_rows"]}
        self.assertEqual("参考", rows["显卡"]["verdict"])

    def test_previous_gpu_log_cannot_fill_current_vram_version(self) -> None:
        report = _report(vram_mb=12288)
        report["gpu"]["adapters"][0]["name"] = "GTX 1060"
        report["crash_evidence"]["adapter_runtime_info"]["name"] = "RTX 3060"
        budget = build_quality_budget(report, _TIER_MAP)
        self.assertIsNone(budget["official_tier"])
        self.assertIsNone(budget["vram_mb"])
        self.assertIn("RTX 3060", str(budget["notes"]))
        self.assertEqual(12288, report["crash_evidence"]["adapter_runtime_info"]["dedicated_vram_mb"])

    def test_incomplete_or_older_windows_build_never_confirms_22h2(self) -> None:
        for caption, build, verdict in (("Windows 11", None, "未获取"), ("Windows 10", 18363, "部分满足")):
            report = _report()
            report["system"].update(os_caption=caption, os_build=build)
            card = build_device_card(report, None, _TIER_MAP)
            row = next(r for r in card["spec_rows"] if r["item"] == "操作系统")
            self.assertEqual(verdict, row["verdict"])
            self.assertNotIn("满足平衡", row["actual"])
            self.assertNotIn("整体满足", card["verdict"])

    def test_tier_map_asset_is_loadable(self) -> None:
        self.assertEqual(3, len(_TIER_MAP.get("tiers") or []))
        self.assertEqual(10, len(_TIER_MAP.get("scale_keys") or []))

    def test_over_budget_keeps_official_tier_and_offers_candidates(self) -> None:
        """正常：显存超预算时保留官方极致档结论，仅另列待验证的子项对照候选。"""
        result = build_quality_budget(
            _report(vram_mb=12288, used_mb=14200, budget_mb=11000, settings=_ALL_ULTRA),
            _TIER_MAP,
        )
        self.assertEqual("ok", result["status"])
        self.assertEqual("local_budget", result["budget_basis"])
        self.assertAlmostEqual(1.29, result["over_budget_ratio"], places=2)
        self.assertEqual("ultra", result["current_tier"])
        self.assertEqual("ultra", result["official_tier"])
        self.assertEqual("极致档", result["official_tier_label"])
        self.assertEqual("ultra", result["recommended_tier"])
        self.assertEqual("official_gpu_match", result["tier_basis"])
        self.assertEqual(len(result["suggested_downgrade"]), 1)
        self.assertEqual(result["suggested_downgrade"][0]["key"], "sg.TextureQuality")
        first = result["suggested_downgrade"][0]
        self.assertEqual({"key", "label", "from", "to"}, set(first))
        self.assertEqual("极致", first["from"])
        self.assertEqual("高", first["to"])
        self.assertTrue(result["candidate_stability_options"])
        for opt in result["candidate_stability_options"]:
            self.assertEqual("待验证假设", opt["status"])
        self.assertIsNone(result["expected_peak_mb"])

    def test_missing_budget_line_does_not_fabricate_ratio(self) -> None:
        """边界：没有 Local Budget 行时不得用显存容量硬算代替。"""
        result = build_quality_budget(_report(vram_mb=12288), _TIER_MAP)
        self.assertIsNone(result["over_budget_ratio"])
        self.assertEqual("insufficient", result["budget_basis"])
        self.assertTrue(any("缺少同一时刻的显存用量或预算" in n for n in result["notes"]))
        self.assertEqual("ultra", result["official_tier"])
        self.assertEqual("ultra", result["recommended_tier"])

    def test_no_evidence_still_uses_gpu_official_tier(self) -> None:
        """显卡已知但缺日志/ini 数据时，官方建议档位仍由显卡门槛决定。"""
        result = build_quality_budget(_report(), _TIER_MAP)
        self.assertEqual("ok", result["status"])
        self.assertEqual("insufficient", result["budget_basis"])
        self.assertEqual("official_gpu_match", result["tier_basis"])
        self.assertEqual("ultra", result["recommended_tier"])
        self.assertEqual("极致档", result["official_tier_label"])
        self.assertEqual([], result["suggested_downgrade"])
        self.assertFalse(result["current_reading"]["available"])
        self.assertNotIn("未确认", repr(result["current_reading"]))

    def test_unknown_gpu_does_not_invent_fixed_tier_label(self) -> None:
        rep = _report()
        rep["gpu"] = {"adapters": [], "has_discrete_gpu": False}
        result = build_quality_budget(rep, _TIER_MAP)
        self.assertEqual("unresolved", result["tier_basis"])
        self.assertIsNone(result["official_tier_label"])
        self.assertIsNone(result["recommended_tier"])
        self.assertIn("官方三档", result["reason"])

    def test_rtx5070_ultra_with_xyp_private_ini_and_web_source(self) -> None:
        rep = _report()
        rep["gpu"]["adapters"] = [{"name": "NVIDIA GeForce RTX 5070", "gpu_kind": "discrete"}]
        rep["game_config"]["user_settings"] = {
            "exists": True,
            "status": "private_encoded",
            "values": {},
            "diagnostics": {
                "format": "xyp_private_encoded",
                "read_note": "该配置文件为游戏 _XYP_ 私有编码格式，按红线不逆向解密。",
            },
        }
        rep["official_verification"] = {
            "mode": "web_snapshot_verified",
            "effective_tiers": _TIER_MAP["tiers"],
            "tier_source": {
                "title": "《无限暖暖》机型配置说明",
                "url": "https://infinitynikki.nuanpaper.com/news/1173",
                "published_at": "2026-11-25",
                "applicable_version": "3.0",
                "retrieved_at": "2026-12-25T12:00:00+08:00",
                "origin": "web_snapshot_verified",
                "evidence_level": "官方确认",
            },
        }
        budget = build_quality_budget(rep, _TIER_MAP)
        card = build_device_card(rep, budget, _TIER_MAP)
        self.assertEqual("ultra", budget["official_tier"])
        self.assertEqual("极致档", budget["official_tier_label"])
        self.assertEqual("极致档", budget["recommended_tier_label"])
        self.assertEqual("web_snapshot_verified", budget["tier_source"]["origin"])
        self.assertIn("https://infinitynikki.nuanpaper.com/news/1173", budget["reason"])
        self.assertIn("_XYP_", card["tier"]["current_label"])
        self.assertIn("设置", "".join(card["tier"]["current_reading"]["check_steps"]))
        self.assertNotIn("未确认", repr(card["tier"]))
        rows = {r["item"]: r for r in card["spec_rows"]}
        self.assertEqual("满足", rows["显卡"]["verdict"])
        self.assertEqual("满足", rows["内存"]["verdict"])
        self.assertEqual("满足", rows["操作系统"]["verdict"])

    def test_os_below_24h2_is_partial_and_disclosed_not_silent_downgrade(self) -> None:
        rep = _report()
        rep["system"]["os_build"] = "22631"
        card = build_device_card(rep, None, _TIER_MAP)
        rows = {r["item"]: r for r in card["spec_rows"]}
        self.assertEqual("部分满足", rows["操作系统"]["verdict"])
        self.assertEqual("极致档", card["tier"]["official_tier_label"])

    def test_tier_helpers_are_conservative(self) -> None:
        self.assertIsNone(tier_by_vram(None, _TIER_MAP))
        self.assertEqual("refined", tier_by_vram(8192, _TIER_MAP))
        key, levels, dist = tier_from_settings({"sg.ShadowQuality": "2"}, _TIER_MAP)
        self.assertIsNone(key, "少于 3 个可读画质项时不应猜档位")
        self.assertEqual(1, len(levels))
        self.assertIsNone(dist)


class DeviceCardTests(unittest.TestCase):
    def test_full_machine_summary_and_verdict(self) -> None:
        """正常：设备摘要一句话讲清，16GB 报成 15.62GB 不应误判。"""
        report = _report(vram_mb=12288)
        report["system"]["total_ram_gb"] = 15.62
        card = build_device_card(report, None, _TIER_MAP)

        self.assertTrue(card["available"])
        self.assertIn("Intel Core i5-12400F", card["summary_line"])
        self.assertIn("NVIDIA GeForce RTX 3060", card["summary_line"])
        self.assertIn("15.62GB 内存", card["summary_line"])

        rows = {r["item"]: r for r in card["spec_rows"]}
        self.assertEqual("满足", rows["内存"]["verdict"])
        self.assertEqual("满足", rows["显卡"]["verdict"])
        self.assertEqual("满足", rows["独显模式"]["verdict"])
        self.assertEqual("ok", card["verdict_level"])
        self.assertIn("官方", card["verdict"])
        self.assertIn("极致档", card["verdict"])
        self.assertNotIn("问题更可能来自软件侧", card["verdict"])
        self.assertIsNone(card["optional_advice"])

    def test_no_game_cannot_be_judged_as_short_of_space(self) -> None:
        """边界：未定位到游戏时不能把剩余空间判成不满足。"""
        report = _report()
        report["game_discovery"] = {"found": False, "install_dir": None}
        card = build_device_card(report, None, _TIER_MAP)
        rows = {r["item"]: r for r in card["device_rows"]}
        self.assertEqual("未自动定位到安装目录", rows["游戏位置"]["value"])
        self.assertTrue(card["available"])

    def test_integrated_only_is_partial_not_failure(self) -> None:
        """边界：只有核显时用「部分满足」，不得出现否定式评价。"""
        report = _report()
        report["gpu"] = {
            "adapters": [{"name": "Intel UHD Graphics 770", "gpu_kind": "integrated"}],
            "has_discrete_gpu": False,
            "only_integrated": True,
        }
        card = build_device_card(report, None, _TIER_MAP)
        rows = {r["item"]: r for r in card["spec_rows"]}
        self.assertEqual("部分满足", rows["显卡"]["verdict"])
        self.assertEqual("部分满足", rows["独显模式"]["verdict"])
        self.assertEqual("partial", card["verdict_level"])
        self.assertIn("存在差异", card["verdict"])

    def test_low_end_advice_is_gated_and_framed(self) -> None:
        """边界：低端卡 + 两次实证崩溃才允许出现一次末尾建议，且必须带前后缀。"""
        signatures = [
            {"category": "gpu_crash", "count": 1},
            {"category": "resource_exhaustion", "count": 1},
        ]
        report = _report(vram_mb=4096, used_mb=6000, budget_mb=4000, signatures=signatures)
        card = build_device_card(report, None, _TIER_MAP)
        advice = card["optional_advice"]
        self.assertIsNotNone(advice)
        self.assertTrue(advice.startswith("如后续希望"))
        self.assertIn("这不是当前问题的前提", advice)

        # 同样的硬件，但没有实证崩溃时不应提硬件建议
        quiet = build_device_card(_report(vram_mb=4096, used_mb=6000, budget_mb=4000), None, _TIER_MAP)
        self.assertIsNone(quiet["optional_advice"])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
