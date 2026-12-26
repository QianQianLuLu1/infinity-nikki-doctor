"""Wording guard: the report must not push users toward replacing hardware (M4/T21).

Why this test exists:
    The product requirement is explicit — the report should tell a player *what machine this
    is*, *how it compares with the official requirements*, and *which tier to run*, using
    plain and tactful language. It must not read like "your PC is too weak". That is a
    wording promise, and wording promises rot silently, so it is pinned down here:

    1. No banned phrase (see `assets/wording_rules.json`) in any rendered format.
    2. The device facts stay ahead of the advice: in markdown the device summary line sits at the
       top and the device section comes after the evidence sections but before hypotheses and
       candidate actions; in HTML the `device` block sits in the first-screen overview in the
       same order (`top3` -> `evidence` -> `device` -> hypotheses/actions).
    3. Hardware-related advice, if any, appears only in the final section, wrapped in the
       required prefix/suffix.

Zero I/O risk: reads one JSON asset and renders in memory; no writes, no subprocess.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from scripts.report_html_report import render_html_report
from scripts.report_markdown_report import render_markdown_report
from scripts.report_i18n import tr

SKILL_ROOT = Path(__file__).resolve().parents[1]
RULES = json.loads((SKILL_ROOT / "assets" / "wording_rules.json").read_text(encoding="utf-8"))

BANNED = tuple(RULES["banned_phrases"])
FRAMING = RULES["required_framing"]
CARD_HEADING = tr("zh-CN", "card.title")
CARD_SUMMARY = tr("zh-CN", "card.summary")

# 8 symptom branches from the approved plan (P2 wires them into triage; the guard is
# branch-agnostic on purpose so it keeps working once triage lands).
BRANCHES = (
    "launch_fail",
    "update_fail",
    "crash_in_play",
    "crash_rt",
    "crash_scene",
    "crash_on_exit",
    "gpu_timeout",
    "app_hang",
    "loading_stall",
    "unknown",
)

_DIMENSION_BY_BRANCH = {
    "launch_fail": "init_failure",
    "update_fail": "update_or_resource_issue",
    "crash_in_play": "resource_exhaustion",
    "crash_rt": "gpu_crash",
    "crash_scene": "scene_or_version_issue",
    "crash_on_exit": "init_failure",
    "gpu_timeout": "gpu_crash",
    "app_hang": "scene_or_version_issue",
    "loading_stall": "init_failure",
    "unknown": "gpu_crash",
}


def _base_report(branch: str, card: dict) -> dict:
    return {
        "schema_version": "m2.v1",
        "skill_version": "0.3.0",
        "mode": "M2_READ_ONLY",
        "generated_at_utc": "2026-12-25T00:00:00+00:00",
        "lang": "zh-CN",
        "redaction": {"applied": True},
        "write_policy": {"default_zero_write": True, "note": "全程只读"},
        "game_discovery": {"found": True, "install_dir": "D:/Games/InfinityNikki", "source": "steam"},
        "system": {"os_caption": "Microsoft Windows 11", "os_build": "22631", "total_ram_gb": 32.0},
        "cpu": {"name": "Intel Core i5-12400F", "cores": 6, "logical": 12, "available": True},
        "gpu": {
            "adapters": [{
                "name": "NVIDIA GeForce RTX 3060",
                "gpu_kind": "discrete",
                "driver_version": "32.0.15.6636",
                "driver_date": "2026-11-20",
            }],
            "has_discrete_gpu": True,
            "only_integrated": False,
        },
        "storage": {"free_gb": 148.0, "media_type": "SSD", "meets_60gb_recommendation": True},
        "processes": {"overlay_hits": []},
        "shader_caches": [],
        "game_layout": {},
        "runtime_libs": {},
        "game_config": {"user_settings": {"values": {"sg.ShadowQuality": "3"}}},
        "top_reasons": [],
        "crash_classification": {
            "classification_status": "classified",
            "leading_dimension": _DIMENSION_BY_BRANCH[branch],
            "leading_dimension_label": "GPU 崩溃",
            "dimensions": {},
        },
        "crash_evidence": {},
        "guide_cards": [],
        "official_known_issues": [],
        "probes": [{"name": "device_card", "status": "ok", "elapsed_ms": 3, "note": "ok"}],
        "scope_notice": {"covered": "只读采集", "not_covered": "写操作"},
        "device_card": card,
    }


def _card_ok() -> dict:
    return {
        "available": True,
        "summary_line": "Intel Core i5-12400F / NVIDIA GeForce RTX 5070 / 32GB 内存 / Windows 11（Build 26100）",
        "device_rows": [
            {"item": "处理器", "value": "Intel Core i5-12400F（6 核 / 12 线程）"},
            {"item": "显卡", "value": "NVIDIA GeForce RTX 5070（独立显卡），驱动 32.0.15.6636"},
            {"item": "显存", "value": "引擎识别约 12GB"},
        ],
        "spec_rows": [
            {"item": "显卡", "official": "极致 RTX 3060", "actual": "RTX 5070（对应官方 极致档 参考区间）", "verdict": "满足"},
            {"item": "内存", "official": "16GB", "actual": "32GB", "verdict": "满足"},
        ],
        "verdict_level": "ok",
        "verdict": "硬件对照官方各档参考门槛整体满足（显卡、内存），官方基准建议画质档位为 极致档；不构成闪退根因结论。",
        "tier": {
            "official_tier": "ultra",
            "official_tier_label": "极致档",
            "recommended": "ultra",
            "recommended_label": "极致档",
            "confirmation_label": "官方配置对照结论",
            "current_label": "本地 ini 不直接显示当前预设：GameUserSettings.ini 为游戏 _XYP_ 私有编码格式（按红线不解密）",
            "current_reading": {
                "available": False,
                "summary": "本地 ini 不直接显示当前预设：GameUserSettings.ini 为游戏 _XYP_ 私有编码格式（按红线不解密）",
                "detail": "配置文件采用 _XYP_ 私有编码存储；按红线不逆向解密。",
                "check_steps": ["游戏内打开 设置 → 图像 查看当前画质预设"],
            },
            "anchor": "官方极致配置参考：RTX 3060 / RX 7600 XT / Arc A750",
            "source": {
                "title": "《无限暖暖》机型配置说明",
                "url": "https://infinitynikki.nuanpaper.com/news/1173",
                "published_at": "2026-11-25",
                "retrieved_at": "2026-12-25T12:00:00+08:00",
                "applicable_version": "3.0",
                "origin": "web_snapshot",
                "evidence_level": "官方确认",
            },
            "reason": "显卡 RTX 5070 高于官方极致配置参考显卡 RTX 3060",
            "adjustments": [],
            "advisory": ["光线追踪：关闭"],
            "expected_peak_mb": None,
            "notes": ["显存上限与子项数值映射属于机制粗估【技术推断】"],
            "status": "ok",
        },
        "optional_advice": None,
        "note": "以上为只读采集到的本机信息与官方公开配置的对照事实，供执行 Agent 分析参考，不预设闪退根因。",
    }


def _card_partial_with_advice() -> dict:
    card = _card_ok()
    card["verdict_level"] = "partial"
    card["verdict"] = "与官方三档配置参考相比，内存存在差异（供执行 Agent 结合现场验证核对）"
    card["optional_advice"] = (
        "如后续希望在该画质档下获得更稳定的体验，可考虑在更换设备或加装显卡时参考官方推荐配置；"
        "这不是当前问题的前提，先完成上面的设置调整再看"
    )
    return card


def _card_unavailable() -> dict:
    return {"available": False, "summary_line": "未获取到设备信息"}


class WordingGuardTests(unittest.TestCase):
    def test_no_banned_phrase_in_any_format(self) -> None:
        """正常：8 分支 × 3 种卡片 × 3 格式，均不得出现禁用词。"""
        cards = {"ok": _card_ok(), "partial": _card_partial_with_advice(), "empty": _card_unavailable()}
        hits: list[str] = []
        for branch in BRANCHES:
            for name, card in cards.items():
                report = _base_report(branch, card)
                outputs = {
                    "markdown": render_markdown_report(report, {}, "zh-CN"),
                    "html": render_html_report(report, {}, "zh-CN"),
                    "json": json.dumps(report, ensure_ascii=False),
                }
                for fmt, text in outputs.items():
                    for phrase in BANNED:
                        if phrase in text:
                            hits.append(f"{branch}/{name}/{fmt}: {phrase}")
        self.assertEqual([], hits, "报告出现劝退式措辞：\n" + "\n".join(hits))

    def test_device_card_after_evidence_before_hypotheses(self) -> None:
        """正常：设备事实先于建议——Markdown 顶部有设备摘要行，设备卡章节在证据链之后、分诊/候选动作之前；HTML 同序。"""
        rule = RULES["device_summary_position"]
        for branch in BRANCHES:
            card = _card_ok()
            report = _base_report(branch, card)
            md = render_markdown_report(report, {}, "zh-CN")
            lines = md.splitlines()

            summary_label = "- **" + tr("zh-CN", rule["summary_key"])
            summary_line = next(
                (i + 1 for i, ln in enumerate(lines) if ln.startswith(summary_label) and card["summary_line"] in ln),
                None,
            )
            self.assertIsNotNone(summary_line, f"{branch}: Markdown 顶部缺少设备摘要行")
            self.assertLessEqual(summary_line, int(rule["summary_max_line"]), f"{branch}: 设备摘要行在第 {summary_line} 行，超出前 {rule['summary_max_line']} 行")
            self.assertIn(CARD_SUMMARY, md)

            h2_lines = [ln for ln in lines if ln.startswith("## ")]

            def h2_index(title_key: str) -> int | None:
                title = tr("zh-CN", title_key)
                return next((i for i, ln in enumerate(h2_lines) if title in ln), None)

            device_index = h2_index("card.title")
            self.assertIsNotNone(device_index, f"{branch}: Markdown 缺少设备卡标题")
            after_index = h2_index(rule["after_heading_key"])
            self.assertIsNotNone(after_index, f"{branch}: Markdown 缺少 {rule['after_heading_key']}")
            self.assertLess(after_index, device_index, f"{branch}: 设备卡未排在证据链章节之后")
            for before_key in rule["before_heading_keys"]:
                before_index = h2_index(before_key)
                if before_index is not None:
                    self.assertLess(device_index, before_index, f"{branch}: 设备卡未排在 {before_key} 之前")

            html = render_html_report(report, {}, "zh-CN")
            position = {key: html.index(f'id="{key}"') for key in ("top3", "evidence", "device", "official-verification")}
            self.assertLess(position["top3"], position["evidence"], f"{branch}: HTML 结论段应早于证据链")
            self.assertLess(position["evidence"], position["device"], f"{branch}: HTML 设备段应在首屏证据链之后")
            self.assertLess(position["device"], position["official-verification"], f"{branch}: HTML 设备段应早于官方核验来源段")

    def test_hardware_advice_only_at_the_end_with_framing(self) -> None:
        """边界：硬件建议若出现，必须在最末段且带规定前后缀。"""
        report = _base_report("crash_in_play", _card_partial_with_advice())

        md = render_markdown_report(report, {}, "zh-CN")
        self.assertIn(FRAMING["hardware_advice_prefix"], md)
        self.assertIn(FRAMING["hardware_advice_suffix"], md)
        tail_headings = [ln for ln in md.splitlines() if ln.startswith("## ")][-1]
        self.assertIn(FRAMING["hardware_advice_section"], tail_headings, "可选建议必须作为最后一节出现")

        html = render_html_report(report, {}, "zh-CN")
        self.assertLess(html.index('id="scope"'), html.index('id="optional"'), "HTML 可选建议必须排在最后")
        self.assertIn(FRAMING["hardware_advice_section"], html)

    def test_advice_absent_by_default(self) -> None:
        """异常/基线：没有达标证据时，报告里不应出现硬件建议段。"""
        report = _base_report("crash_rt", _card_ok())
        md = render_markdown_report(report, {}, "zh-CN")
        self.assertNotIn(FRAMING["hardware_advice_section"], md)
        self.assertNotIn(FRAMING["hardware_advice_prefix"], md)

    def test_verdict_vocabulary_is_limited(self) -> None:
        """边界：对照结论只能用约定词汇，不接受主观评价词。"""
        allowed = set(RULES["verdict_vocabulary"])
        card = _card_partial_with_advice()
        for row in card["spec_rows"]:
            self.assertIn(row["verdict"], allowed)
        for phrase in ("很好", "较差", "极差", "垃圾"):
            self.assertNotRegex(card["verdict"], re.escape(phrase))

    def test_official_verification_section_and_no_unknown_tier_wording(self) -> None:
        """官方核验段存在、来源齐全，不出现“当前档位未确认”或旧硬编码“推荐档”。"""
        from scripts.parse_official_snapshot import build_official_verification
        from scripts.report_device_card import build_device_card
        from scripts.parse_quality_budget import build_quality_budget
        from scripts.collect_tier_map import load_tier_map

        tmap = load_tier_map()
        report = _base_report("crash_rt", _card_ok())
        report["game_config"]["user_settings"] = {"status": "private_encoded", "exists": True, "values": {}}
        report["official_verification"] = build_official_verification(None, tmap, generated_at="2026-12-25T12:00:00+08:00")
        report["device_card"] = build_device_card(report, build_quality_budget(report, tmap), tmap)

        html = render_html_report(report, {}, "zh-CN")
        md = render_markdown_report(report, {}, "zh-CN")
        for text in (html, md):
            self.assertIn("官方资料核验", text)
            self.assertIn("极致档", text)
            self.assertIn("https://infinitynikki.nuanpaper.com/news/1173", text)
            self.assertIn("2026-11-25", text)
            self.assertIn("3.0", text)
            self.assertNotIn("当前档位未确认", text)
            self.assertNotIn("推荐档", text)
        self.assertIn('id="device"', html)
        self.assertIn('id="official-verification"', html)
        self.assertLess(html.index('id="top3"'), html.index('id="device"'), "HTML 结论段应早于设备段")
        self.assertLess(html.index('id="device"'), html.index('id="official-verification"'))
        self.assertNotIn("问题更可能来自软件侧", html)
        self.assertNotIn("问题更可能来自软件侧", md)

    def test_pending_hypotheses_and_candidate_actions_wording(self) -> None:
        report = _base_report("crash_rt", _card_ok())
        report["actions"] = {
            "items": [{
                "kind": "command", "title": "参考驱动核对", "why": "候选线索", "argv": ["pnputil", "/enum-drivers"],
                "verify": ["重启后复跑诊断"], "rollback": [], "notes": [],
            }]
        }
        html = render_html_report(report, {}, "zh-CN")
        md = render_markdown_report(report, {}, "zh-CN")
        for text in (html, md):
            self.assertNotIn("我直接执行的命令", text)
            self.assertNotIn("只有你能做的", text)
            self.assertNotIn("我在界面上替你操作", text)
            self.assertNotIn("这些步骤由我执行", text)
        self.assertIn("candidate_reference_only", md)

    def test_html_omits_empty_actions_and_bare_ini_table(self) -> None:
        report = _base_report("crash_in_play", _card_ok())
        report["actions"] = {"items": [], "count": 0}
        report["game_config"] = {
            "user_settings": {
                "status": "private_encoded",
                "path_label": "GameUserSettings.ini",
                "values": {},
                "diagnostics": {"read_note": "文件以 _XYP_ 私有编码封装，请在游戏内设置页核对当前画质等级"},
            },
            "warnings": [],
        }
        html = render_html_report(report, {}, "zh-CN")
        md = render_markdown_report(report, {}, "zh-CN")
        self.assertNotIn('id="actions"', html)
        self.assertIn('id="actions"', render_html_report(
            dict(report, actions={"items": [{"kind": "manual", "title": "参考", "why": "w", "manual_reason": "需人工"}]}),
            {}, "zh-CN",
        ))
        self.assertIn("_XYP_ 私有编码封装", html)
        self.assertIn("_XYP_ 私有编码封装", md)
        self.assertNotIn('<td colspan="2" class="muted">—</td>', html)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()