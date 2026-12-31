"""Tests for the M3 bilingual report layer: i18n catalog, HTML renderer, CLI validation."""

from __future__ import annotations

import copy
import html
import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

if __package__:
    from .html_checks import ABOUT_URLS, LinkAudit, link_errors
else:
    from html_checks import ABOUT_URLS, LinkAudit, link_errors

from scripts.actions_catalog import build_actions
from scripts.actions_restart_gate import build_restart_gate
from scripts.collect_tier_map import load_tier_map
from scripts.parse_blame_ranker import classify_crash_dimensions, rank_top_reasons
from scripts.parse_official_snapshot import build_official_verification
from scripts.parse_quality_budget import build_quality_budget
from scripts.parse_signature_rules import CATEGORY_ORDER
from scripts.report_device_card import build_device_card
from scripts.report_html_report import render_html_report
from scripts.report_html_shared import as_dict
from scripts.report_html_theme import CSS, JS
from scripts.report_i18n import (
    DEFAULT_LANG,
    SUPPORTED_LANGS,
    catalog_completeness,
    load_catalog,
    normalize_lang,
    tr,
)
from scripts.report_support_bundle import build_support_bundle
from scripts.report_writer import write_report_file
from scripts import triage_planner
from scripts.triage_symptom_branches import BRANCHES
from scripts.validate import (
    OUTPUT_SUFFIX_BY_FORMAT,
    ValidationError,
    validate_deep_seconds,
    validate_format_and_redact,
    validate_lang,
)

_XSS = "<script>alert('xss')</script>"

_SAMPLE_REPORT = {
    "schema_version": "m2.v1",
    "skill_version": "0.3.0",
    "mode": "M2_READ_ONLY",
    "generated_at_utc": "2026-01-01T00:00:00+00:00",
    "lang": "zh-CN",
    "redaction": {"applied": True},
    "top_reasons": [
        {
            "rank": 1,
            "title": "示例原因 " + _XSS,
            "score": 78,
            "confidence": "high",
            "confidence_label": "高",
            "evidence_level": "官方资料",
            "evidence_level_tag": "【官方资料】",
            "advice_tier": "immediate",
            "primary_category": "gpu_crash",
            "is_fallback_assumption": False,
            "actions": ["动作一"],
            "evidence": ["证据一 " + _XSS],
        }
    ],
    "crash_classification": {
        "classification_status": "classified",
        "leading_dimension_label": "GPU 崩溃",
        "dimension_order": ["gpu_crash", "cache_corruption", "resource_exhaustion", "init_failure", "scene_or_version_issue"],
        "dimensions": {
            "gpu_crash": {"score": 78, "level_label": "强", "matched_signals": ["dxgi_device_removed"], "label": "GPU 崩溃"},
            "cache_corruption": {"score": 12, "level_label": "弱", "matched_signals": []},
        },
    },
    "advice_summary": {"immediate": ["做 A"], "needs_confirmation": [], "official": []},
    "guide_cards": [
        {
            "card_id": "card_x",
            "title": "示例卡片",
            "summary": "摘要",
            "steps": ["步骤一"],
            "safety_note": "红线",
            "emphasized": True,
            "links": [{"label": "官方", "url": "https://example.invalid/x"}],
        }
    ],
    "system": {"os_caption": "Windows 11", "os_build": "26100", "total_ram_gb": 16, "free_ram_gb": 4, "pagefile": {"policy": "auto"}},
    "gpu": {"has_discrete_gpu": True, "physical_adapter_count": 1, "adapters": [{"name": "GPU X", "vendor": "nvidia", "gpu_kind": "discrete", "driver_version": "1", "driver_date": "2026-01-01"}]},
    "storage": {"drive": "C:", "media_type": "ssd", "free_gb": 100, "meets_60gb_recommendation": True, "install_dir": "<GAME_ROOT>", "path_analysis": {"is_ascii": True}},
    "processes": {
        "items": [{"category": "RTSS", "weight_tier": "high", "instance_count": 1, "window_hit_count": 0, "matched_by": ["process_name"]}],
        "window_scan": {"status": "ok", "scanned_window_count": 3, "matched_window_count": 1},
    },
    "runtime_libs": {
        "vc_runtime": {"x64": {"installed": True, "version": "14.0"}, "x86": {"installed": False}},
        "dotnet": {"installed": True, "label": ".NET 4.8"},
        "missing_critical": [{"name": "vcruntime140.dll", "arch": "x86"}],
        "note": "只读检测",
    },
    "game_config": {
        "psoversion": {"status": "ok", "path_label": "PSOVersion.ini", "values": {"PreCompiledPSOVersion": "1"}},
        "user_settings": {"status": "not_found", "values": {}},
        "warnings": [{"message": "提示"}],
        "note": "只读",
    },
    "crash_evidence": {
        "dumps_metadata": {
            "count": 1,
            "structure": {
                "items": [{"file_hint": "dmp-1", "arch": "x64", "exception_code": "0xC0000005", "exception_name": "ACCESS_VIOLATION", "module_count": 2, "top_modules": ["a.dll", "b.dll"]}],
                "note": "仅结构",
            },
        }
    },
    "deep_profile": {
        "enabled": True,
        "status": "ok",
        "sample_count": 5,
        "duration_sec": 5,
        "counters": [{"counter": "cpu", "min": 1, "max": 2, "avg": 1.5}],
        "findings": [{"severity": "mid", "message": "内存压力"}],
        "note": "采样",
    },
    "probes": [{"name": "p1", "status": "ok", "elapsed_ms": 1, "note": "完成"}],
    "scope_notice": {"covered": "覆盖 " + _XSS, "not_covered": "不覆盖"},
}


class TestI18nCatalog(unittest.TestCase):
    def test_normalize_aliases(self):
        self.assertEqual(normalize_lang("en-US"), "en")
        self.assertEqual(normalize_lang("EN"), "en")
        self.assertEqual(normalize_lang("zh"), DEFAULT_LANG)
        self.assertEqual(normalize_lang("zh-Hans"), DEFAULT_LANG)
        self.assertEqual(normalize_lang(None), DEFAULT_LANG)
        self.assertEqual(normalize_lang("  "), DEFAULT_LANG)
        with self.assertRaises(ValueError):
            normalize_lang("fr-FR")

    def test_catalogs_have_key_parity(self):
        self.assertEqual(set(SUPPORTED_LANGS), {"zh-CN", "en"})
        for lang in SUPPORTED_LANGS:
            report = catalog_completeness(lang)
            self.assertEqual(report["missing"], [], f"{lang} 缺少键：{report['missing']}")
            self.assertEqual(report["extra"], [], f"{lang} 多余键：{report['extra']}")
            self.assertGreater(report["keys"], 80)

    def test_catalog_values_are_non_empty_strings(self):
        for lang in SUPPORTED_LANGS:
            for key, value in load_catalog(lang).items():
                self.assertIsInstance(value, str)
                self.assertTrue(value.strip(), f"{lang}:{key} 为空")

    def test_tr_fallback_and_formatting(self):
        self.assertEqual(tr("en", "nope.key"), "nope.key")
        self.assertEqual(tr("fr-FR", "common.yes"), tr(DEFAULT_LANG, "common.yes"))
        self.assertNotEqual(tr("en", "html.nav.classification"), tr("zh-CN", "html.nav.classification"))
        self.assertEqual(tr("zh-CN", "common.yes", extra="ignored"), "是")


class TestHtmlReport(unittest.TestCase):
    def test_renders_self_contained_document(self):
        out = render_html_report(_SAMPLE_REPORT)
        self.assertTrue(out.startswith("<!DOCTYPE html>"))
        self.assertIn('lang="zh-CN"', out)
        self.assertIn("<style>", out)
        self.assertIn("<script>", out)
        self.assertEqual(link_errors(out), [])
        for marker in ('src="http', "<iframe", "<link ", "<script src"):
            self.assertNotIn(marker, out, f"HTML 报告不得引用外部资源：{marker}")
        self.assertNotIn("url(http", out)

    def test_all_dynamic_values_are_escaped(self):
        out = render_html_report(_SAMPLE_REPORT)
        self.assertNotIn("<script>alert", out)
        self.assertIn("&lt;script&gt;", out)

    def test_official_links_are_inert_text(self):
        out = render_html_report(_SAMPLE_REPORT)
        self.assertIn("https://example.invalid/x", out)
        self.assertNotIn('href="https://example.invalid/x"', out)

    def test_about_is_localized_after_the_shared_footer(self):
        for lang, title, labels in (
            ("zh-CN", "关于", ("抖音", "小红书", "哔哩哔哩", "闲鱼")),
            ("en", "About", ("Douyin", "Xiaohongshu", "Bilibili", "Xianyu")),
        ):
            out = render_html_report(_SAMPLE_REPORT, lang=lang)
            self.assertEqual(link_errors(out), [])
            about = out.split("</footer>", 1)[1].split("<script>", 1)[0]
            self.assertIn(f">{title}</h2>", about)
            self.assertEqual(about.count("<svg "), 4)
            for link, label in zip(about.split("<a ")[1:], labels):
                self.assertIn(label, link.split("</a>")[0])

    def test_about_uses_the_same_brand_paths_as_meow_star_map(self):
        # Hash the original SVG d attributes, independent of CSS and the inline wrapper.
        # Simple Icons 16.42.0, identical to the three paths in Meow Star Map's About section.
        expected = (
            ("douyin", 3, "4ad895b5783ca940f270665bef1210fb79a34e39c15a61b3aece0eac436c36d1"),
            ("xiaohongshu", 1, "1d15f62d2a7d33f664fe682a597ec239803c55dbb100736cc21079088d3701ef"),
            ("bilibili", 1, "d2249110c56058dcec27af09b5a6dae0409a0020e8beba30d17727fade48deda"),
        )
        page = render_html_report(_SAMPLE_REPORT)
        about = page.split("</footer>", 1)[1].split("</section>", 1)[0]
        links = about.split("<a ")[1:]
        self.assertEqual(len(links), 4)
        for link, (key, layers, digest) in zip(links, expected):
            with self.subTest(platform=key):
                doc = _DocParser(link)
                self.assertEqual([a["viewbox"] for tag, a in doc.tags if tag == "svg"], ["0 0 24 24"])
                paths = [a["d"] for tag, a in doc.tags if tag == "path"]
                self.assertEqual([sha256(d.encode("ascii")).hexdigest() for d in paths], [digest] * layers)
        self.assertIn("Simple Icons 16.42.0", page)
        self.assertIn("CC BY-SA 4.0", page)
        self.assertNotIn("IconPark", page)

    def test_only_fixed_safe_links_are_allowed_in_about(self):
        out = render_html_report(_SAMPLE_REPORT)
        self.assertEqual(link_errors(out), [])
        for unsafe in (
            out.replace(ABOUT_URLS[0], "https://example.invalid/"),
            out.replace(ABOUT_URLS[1], ABOUT_URLS[2]),
            out.replace(' target="_blank"', "", 1),
            out.replace('rel="noopener noreferrer"', 'rel="noopener"', 1),
            out.replace("</main>", f'<a href="{ABOUT_URLS[0]}">extra</a></main>'),
            out.replace('class="nikki-about"', 'class="unexpected"'),
        ):
            self.assertTrue(_markup_violations(unsafe))

    def test_english_render_translates_structure(self):
        zh = render_html_report(_SAMPLE_REPORT, lang="zh-CN")
        en = render_html_report(_SAMPLE_REPORT, lang="en")
        self.assertIn('lang="en"', en)
        self.assertIn(tr("en", "html.nav.classification"), en)
        self.assertNotIn(tr("zh-CN", "html.nav.classification"), en)
        self.assertIn(tr("en", "table.dimension"), en)
        self.assertNotIn(tr("zh-CN", "table.dimension"), en)
        self.assertIn(tr("zh-CN", "table.dimension"), zh)
        # Dimension labels come from the catalog, not from the Chinese report payload.
        self.assertIn(tr("en", "dim.gpu_crash"), en)

    def test_report_lang_field_drives_render(self):
        report = dict(_SAMPLE_REPORT, lang="en")
        out = render_html_report(report)
        self.assertIn('lang="en"', out)

    def test_dimension_filter_buttons_cover_all_dimensions(self):
        out = render_html_report(_SAMPLE_REPORT)
        self.assertIn('data-dim="all"', out)
        self.assertIn('class="filters"', out)
        for dim in CATEGORY_ORDER:
            self.assertGreaterEqual(out.count(f'data-dim="{dim}"'), 1, f"{dim} 应有筛选按钮")
        # 1 "all" button + the six canonical dimensions (no data-dim outside the catalog here)
        self.assertEqual(out.count('<button type="button" data-dim='), 1 + len(CATEGORY_ORDER))
        self.assertIn('class="filters"', out)

    def test_empty_report_does_not_raise(self):
        out = render_html_report(None)
        self.assertIn("<!DOCTYPE html>", out)
        self.assertIn(tr(DEFAULT_LANG, "html.label.empty"), out)


class TestCliValidation(unittest.TestCase):
    def test_validate_lang(self):
        self.assertEqual(validate_lang("en-US"), "en")
        self.assertEqual(validate_lang(None), DEFAULT_LANG)
        with self.assertRaises(ValidationError):
            validate_lang("ja")

    def test_validate_deep_seconds(self):
        self.assertEqual(validate_deep_seconds(None), 5)
        self.assertEqual(validate_deep_seconds("3"), 3)
        self.assertEqual(validate_deep_seconds(15), 15)
        for bad in (0, 16, -1, "abc", True):
            with self.assertRaises(ValidationError):
                validate_deep_seconds(bad)

    def test_validate_format_and_redact(self):
        validate_format_and_redact("html", "out.html", False)
        with self.assertRaises(ValidationError):
            validate_format_and_redact("pdf", None, False)
        with self.assertRaises(ValidationError):
            validate_format_and_redact("markdown", None, True)
        with self.assertRaises(ValidationError):
            validate_format_and_redact("html", "out.html", True)

    def test_output_suffix_map(self):
        self.assertEqual(OUTPUT_SUFFIX_BY_FORMAT["html"], ".html")
        self.assertEqual(OUTPUT_SUFFIX_BY_FORMAT["markdown"], ".md")


class TestHtmlExportE2E(unittest.TestCase):
    def test_cli_redacts_log_in_event_list_and_marker_labels(self):
        """跳过实际采集，走真实 CLI 脱敏和 HTML 输出，检查折叠原文与可访问标签。"""
        from scripts import run_diagnosis

        report = _rich_report()
        report["crash_evidence"]["timeline"][0]["summary"] = "GPUCrash alpha.demo@example.test 203.0.113.84"
        for lang in ("zh-CN", "en"):
            with patch.object(run_diagnosis, "run_diagnostic", return_value=report), redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(run_diagnosis.main(["--no-history", "--format", "html", "--lang", lang]), 0)
            out = stdout.getvalue()
            self.assertIn(f'lang="{lang}"', out)
            self.assertNotIn("alpha.demo@example.test", out)
            self.assertNotIn("203.0.113.84", out)
            doc = _DocParser(out)
            redacted = "GPUCrash <EMAIL> <IP>"
            self.assertTrue(any(redacted in mark["aria-label"] for mark in doc.by_class("tl-mark")))
            self.assertIn(html.escape(redacted), out.split('class="tl-list"', 1)[1].split("</ol>", 1)[0])

    def test_writes_html_and_rejects_suffix_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "report.html"
            content = render_html_report(_SAMPLE_REPORT, lang="en")
            written = write_report_file(target, content, fmt="html")
            self.assertTrue(written.exists())
            self.assertIn("<!DOCTYPE html>", written.read_text(encoding="utf-8"))

            with self.assertRaises(ValidationError):
                write_report_file(Path(tmp) / "report.md", content, fmt="html")
            # second write of the same path must fail without --force
            with self.assertRaises(ValidationError):
                write_report_file(target, content, fmt="html")


# ---------------------------------------------------------------------------
# Conclusion-first first screen: structure, evidence chain, dimension filter, safety.
# ---------------------------------------------------------------------------

_XSS_ATTR = '80%" onmouseover="alert(1)'
_XSS_IMG = "<img src=x onerror=alert(1)>"
_SKILL_ROOT = Path(__file__).resolve().parents[1]
_FIXTURES = _SKILL_ROOT / "tests"
_CN_DIGITS = "一二三四五六七八九十"

# The professional view keeps the full evidence chain, scores and optional raw candidates.
_NARRATIVE_ORDER = (
    "top3", "evidence", "device", "triage", "actions",
    "official-verification", "classification", "advice", "cards", "env",
    "runtime", "config", "dumps", "deep", "probes", "scope",
)
_NEW_KEY_FAMILIES = (
    "html.compact.", "html.kpi.", "html.top3.", "html.ev.", "html.triage.", "html.actions.", "html.cls.",
    "html.env.", "html.table.", "html.device.", "html.ov.", "html.scope.", "html.probes.",
    "source.", "dim.",
)
# Keys the rich fixture does not reach because they label a data state it never enters (a missing
# tier, an unavailable source, another triage branch, ...). Each one must still be rendered by a
# state variant below — a key no state ever renders is a dead key and fails the guard.
_CONDITIONAL_KEYS = frozenset({
    "html.actions.risk.high", "html.actions.risk_unknown", "html.actions.settings_uri",
    "html.actions.kind.manual", "html.actions.manual_reason", "html.actions.risk.low",
    "html.device.adjust_note", "html.device.confirmation_default", "html.device.stability_title",
    "html.device.tier_missing",
    "html.env.gpu_contention", "html.env.gpu_not_run", "html.env.gpu_usage_missing",
    "html.ev.source_unavailable", "html.ev.timeline_empty", "html.top3.empty",
    "html.ov.access_snippet", "html.ov.generated", "html.ov.issue_acknowledged",
    "html.ov.no_fix_version", "html.ov.not_retrieved", "html.ov.source_title_default",
    "html.triage.keywords", "html.triage.source.answer", "html.triage.source.default",
    "html.triage.source.hint", "html.triage.verify_default",
})
_ALLOWED_ATTRS = frozenset({
    "class", "id", "style", "title", "href", "role", "open", "type", "lang", "charset", "name",
    "content", "colspan", "aria-pressed", "aria-label", "data-dim", "data-dim-mode", "data-kind",
    "aria-live", "aria-hidden", "aria-labelledby", "hidden", "tabindex", "data-empty", "data-filter-list",
    "data-rank", "data-source", "data-dim-scope",
    "autocomplete", "checked", "for", "viewbox", "d", "data-copied", "data-select",
})
_STYLE_RE = re.compile(r"(?:width|left):(\d+(?:\.\d+)?)%")
# Text that must never appear in the inline script: the report stays offline and never opens anything.
_UNSAFE_SCRIPT_RE = re.compile(
    r"\b(?:fetch|XMLHttpRequest|WebSocket|sendBeacon|EventSource|WebTransport|Worker|SharedWorker|"
    r"importScripts|Image|innerHTML|outerHTML|insertAdjacentHTML|eval)\b|\bimport\s*\(|"
    r"\bwindow\s*\.\s*open|https?://|\blocation\s*(?:=|\.\s*(?:href|assign|replace))",
    re.I,
)
_EXTERNAL_CSS_RE = re.compile(r"@import\b|@font-face\b|\b(?:url|image-set)\s*\(", re.I)
_KEY_LEAK_RE = re.compile(r"(?<![\w/.-])(?:html|source|dim)\.[a-z_]+(?:\.[a-z_]+)+")


def _rich_crash_evidence(dumps_metadata: dict) -> dict:
    """`crash_evidence` in the exact shape `scripts/parse_crash_correlator.py` returns."""
    return {
        "evidence_available": True,
        "corroborated_signature_count": 3,
        "window_minutes": 10,
        "sources_summary": {
            "ue_logs": {"available": True, "files_scanned": 22, "files_with_crash": 3, "status": "ok", "obfuscated_log_observed": True, "obfuscated_line_ratio": 0.98},
            "crash_contexts": {"available": True, "context_count": 5, "rejected_unsafe_xml": 0, "dumps_metadata_count": 0},
            "wer": {"available": True, "status": "ok", "reports_scanned": 8, "relevant_reports": 1, "appcrash_count": 1, "livekernel_count": 0, "filtered_unrelated_count": 7, "permission_denied_count": 0},
            "event_log": {"query_ok": True, "window_days": 7, "events_scanned_raw": 40, "relevant_events": 1, "filtered_unrelated_count": 39, "kernel_power_41_count": 1},
        },
        "signatures": [
            {
                "rule_id": "ue_gpucrash_context_marker", "category": "gpu_crash",
                "title": "GPUCrash 崩溃上下文 " + _XSS, "evidence_level": "技术推断", "weight": 40,
                "source_link_key": "epic_gpu_crash_guide", "total_count": 5,
                "first_seen_utc": "2026-12-10T02:00:00+00:00", "last_seen_utc": "2026-12-20T06:30:00+00:00",
                "source_types": ["crash_context"], "source_labels": ["CrashContext <b>"],
                "sources_detail": [{
                    "source_type": "crash_context", "source_label": "CrashContext <b> " + _XSS,
                    "source_path": r"<GAME_ROOT>\X6Game\Saved\Crashes",
                }],
                "excerpts": ["CrashType=GPUCrash RHI.FeatureLevel=SM5 " + _XSS, "崩溃时可用物理内存约 742 MB / 总量约 16 GB（4.5%）"],
                "corroborated": True,
                "source_link_url": "https://dev.epicgames.com/documentation/unreal-engine/dealing-with-a-gpu-crash-when-using-unreal-engine",
            },
            {
                "rule_id": "gpu_driver_kernel_module", "category": "gpu_crash",
                "title": "显卡驱动内核模块崩溃记录", "evidence_level": "本机证据", "weight": 30,
                "source_link_key": None, "total_count": 1,
                "first_seen_utc": "2026-12-12T02:00:00+00:00", "last_seen_utc": "2026-12-12T02:00:00+00:00",
                "source_types": ["wer"], "source_labels": ["WER"],
                "sources_detail": [{"source_type": "wer", "source_label": "WER", "source_path": r"%LOCALAPPDATA%\Microsoft\Windows\WER"}],
                "excerpts": ["LiveKernelEvent 141（nvlddmkm）"],
                "corroborated": False, "source_link_url": None,
            },
            {
                "rule_id": "dxgi_device_removed", "category": "gpu_crash",
                "title": "DXGI 设备移除", "evidence_level": "官方资料", "weight": 40,
                "source_link_key": "ms_dxgi_error", "total_count": 3,
                "first_seen_utc": "2026-12-10T02:00:00+00:00", "last_seen_utc": "2026-12-20T06:30:00+00:00",
                "source_types": ["ue_log", "crash_context"], "source_labels": ["UE 日志", "CrashContext"],
                "sources_detail": [
                    {"source_type": "ue_log", "source_label": "UE 日志", "source_path": r"<GAME_ROOT>\X6Game\Saved\Logs"},
                    {"source_type": "crash_context", "source_label": "CrashContext", "source_path": r"<GAME_ROOT>\X6Game\Saved\Crashes"},
                ],
                "excerpts": ["LogD3D12RHI: DXGI_ERROR_DEVICE_REMOVED (0x887A0005)"],
                "corroborated": True, "source_link_url": "https://learn.microsoft.com/en-us/windows/win32/direct3ddxgi/dxgi-error",
            },
            {
                "rule_id": "low_free_ram_pressure", "category": "resource_exhaustion",
                "title": "崩溃瞬间物理内存余量极低", "evidence_level": "技术推断", "weight": 34,
                "source_link_key": None, "total_count": 3,
                "first_seen_utc": "2026-12-12T02:00:00+00:00", "last_seen_utc": "2026-12-20T06:30:00+00:00",
                "source_types": ["crash_context", "ue_log"], "source_labels": ["CrashContext", "UE 日志"],
                "sources_detail": [
                    {"source_type": "crash_context", "source_label": "CrashContext", "source_path": r"<GAME_ROOT>\X6Game\Saved\Crashes"},
                    {"source_type": "ue_log", "source_label": "UE 日志", "source_path": r"<GAME_ROOT>\X6Game\Saved\Logs"},
                ],
                "excerpts": ["可用物理内存低于总量 8%（low_free_ram_pressure）"],
                "corroborated": True, "source_link_url": None,
            },
        ],
        "timeline": [
            {"time_utc": "2026-12-10T02:00:00+00:00", "kind": "crash_context", "summary": "CrashContext（GPUCrash）：DEVICE_HUNG " + _XSS, "signature_rule_id": "ue_gpucrash_context_marker"},
            {"time_utc": "2026-12-12T02:00:00+00:00", "kind": "event_log", "summary": "Display 4101 驱动超时", "signature_rule_id": None},
            {"time_utc": "2026-12-12T02:03:00+00:00", "kind": "wer", "summary": "WER AppCrash（X6Game.exe） 异常码 c0000005", "signature_rule_id": None},
            {"time_utc": "2026-12-20T06:30:00+00:00", "kind": "crash_context", "summary": "CrashContext（GPUCrash）", "signature_rule_id": "ue_gpucrash_context_marker"},
            {"time_utc": "2026-12-20T06:31:00+00:00", "kind": "kernel_power_41", "summary": "Kernel-Power 41 上下文事件", "signature_rule_id": None},
            {"time_utc": "not-a-timestamp " + _XSS, "kind": "ue_log", "summary": "UE 日志签名：时间戳非法的节点", "signature_rule_id": "low_free_ram_pressure"},
        ],
        "clusters": [
            {"start_utc": "2026-12-10T02:00:00+00:00", "end_utc": "2026-12-10T02:00:00+00:00", "event_count": 1, "source_kinds": ["crash_context"], "cross_source": False},
            {"start_utc": "2026-12-12T02:00:00+00:00", "end_utc": "2026-12-12T02:03:00+00:00", "event_count": 2, "source_kinds": ["event_log", "wer"], "cross_source": True},
            {"start_utc": "2026-12-20T06:30:00+00:00", "end_utc": "2026-12-20T06:31:00+00:00", "event_count": 2, "source_kinds": ["crash_context", "kernel_power_41"], "cross_source": True},
        ],
        "latest_relevant_event_utc": "2026-12-20T06:30:00+00:00",
        "official_issue_matches": [],
        "symptom_hints_matched": [{"tag": "device_removed_text", "label": "文本提示设备移除"}],
        "dumps_metadata": dumps_metadata,
        "adapter_runtime_info": None,
        "memory_budget": None,
        "vram_over_subscription": False,
        "driver_comparison": {"driver_changed_since_log": None, "comparison_basis": "末两段版本号比对", "log_driver_version": None, "current_wmi_driver_version": "32.0.15.7698", "note": "缺少日志驱动版本号，未判定驱动是否变更"},
        "driver_changed_since_log": None,
        "context_excerpts_summary": [],
        "crash_context_insights": {},
        "privacy_and_time_notes": ["日志行首时间戳已按本机当前时区解释为 UTC"],
    }


def _rich_report() -> dict:
    """Full-shaped report from the real producers, so the views are checked against true data shapes."""
    report = copy.deepcopy(_SAMPLE_REPORT)
    report.update({
        "skill_version": "0.4.1",
        "cpu": {"name": "Intel Core i7-12700KF", "cores": 12, "logical": 20},
        "processes": {"items": [], "window_scan": {"status": "ok", "scanned_window_count": 3, "matched_window_count": 1}},
        "game_discovery": {"found": True, "install_dir": "D:/Games/InfinityNikki"},
        "gpu_usage": {
            "available": True, "contention_detected": False, "background_consumers": [], "note": "单次只读采样",
            "top": [{"process": "chrome.exe", "utilization": 22, "engine_count": 2, "is_game": False}],
        },
        "system_policy": {"checks": [{"name": "TdrDelay", "status": "ok", "value": 2, "note": "默认值"}], "findings": [], "note": ""},
    })
    report["system"].update({"os_caption": "Microsoft Windows 11 专业版", "os_build": "26100", "total_ram_gb": 15.62})
    report["gpu"]["adapters"][0].update({"name": "NVIDIA GeForce RTX 5070", "vendor": "NVIDIA", "driver_version": "32.0.15.7698"})
    report["gpu"]["user_gpu_preference"] = {"entries": [], "explicit_high_performance_found": False}
    report["game_config"]["user_settings"] = {
        "exists": True, "status": "private_encoded", "values": {},
        "diagnostics": {"read_note": "该配置文件为游戏 _XYP_ 私有编码格式，按红线不逆向解密。"},
    }

    tier_map = load_tier_map()
    snapshot = json.loads((_FIXTURES / "official_snapshot_verified.json").read_text(encoding="utf-8"))
    report["official_verification"] = build_official_verification(snapshot, tier_map, generated_at="2026-12-25T12:00:00+00:00")
    report["quality_budget"] = build_quality_budget(report, tier_map)
    report["device_card"] = build_device_card(report, report["quality_budget"], tier_map)

    report["crash_evidence"] = _rich_crash_evidence(report["crash_evidence"]["dumps_metadata"])
    # The production pipeline asks for three causes; four keep the real `environment` cause in the
    # list, so the one dimension outside the six canonical ones is exercised with genuine ranker output.
    report["storage"].update(free_gb=10, meets_60gb_recommendation=False)
    report["system"]["total_ram_gb"] = 8.0
    report["top_reasons"] = rank_top_reasons(report, top_n=4)
    report["crash_classification"] = classify_crash_dimensions(report)
    # Supply measured contention and memory usage to exercise all four hypotheses.
    triage_sample = dict(report, gpu_usage={"contention_detected": True},
                         quality_budget={"budget_basis": "local_budget", "budget_mb": 1000,
                                         "peak_used_mb": 1200, "over_budget_ratio": 1.2})
    report["triage"] = triage_planner.refine(triage_planner.plan("crash_in_play", None, None, False), triage_sample)
    # Exercise the reference-command view with a concrete system DLL finding.
    report["runtime_libs"]["missing_critical"].append({"name": "dxgi.dll", "arch": "x86"})
    act_snapshot = dict(report)
    act_snapshot["quality_budget"] = report["quality_budget"]
    actions = build_actions(act_snapshot, report["triage"])
    actions["restart_gate"] = build_restart_gate(actions.get("items") or [])
    report["actions"] = actions
    report["restart_gate"] = actions["restart_gate"]
    report["support_bundle"] = build_support_bundle(report)

    # Injection payloads go in last, so every producer still sees real shapes.
    report["top_reasons"][0]["title"] += " " + _XSS
    report["top_reasons"][0]["evidence"].append("原始摘录 " + _XSS_IMG)
    report["device_card"]["device_rows"][0]["value"] += " " + _XSS_IMG
    report["device_card"]["spec_rows"][0]["actual"] += " " + _XSS_ATTR
    hypotheses = report["triage"]["hypotheses"]
    hypotheses.append(dict(
        hypotheses[0], id="appended_hypothesis", label="追加假设 " + _XSS_IMG,
        rank=len(hypotheses) + 1, basis_note="追加线索 " + _XSS_IMG,
        matched_evidence=["gpu_signature"], evidence_deferred=["bg_gpu"],
    ))
    if actions["items"]:
        actions["items"][0]["title"] += " " + _XSS_IMG
    return report


def _routing_answer() -> dict[str, str]:
    """An answer that decides the triage branch (the first routing question of the branch table)."""
    for meta in BRANCHES.values():
        for question in meta.get("questions") or []:
            for value, option in (question.get("options") or {}).items():
                if isinstance(option, dict) and option.get("branch"):
                    return {str(question["key"]): str(value)}
    return {}


def _state_variants(base: dict) -> dict[str, dict]:
    """Data states the rich fixture never enters; together they must render every conditional label."""
    offline = copy.deepcopy(base)
    offline["top_reasons"] = []
    offline["crash_evidence"] = {
        "sources_summary": {
            "ue_logs": {"available": False}, "crash_contexts": {"available": False},
            "wer": {"available": False}, "event_log": {"query_ok": False},
        },
        "timeline": [dict(base["crash_evidence"]["timeline"][0], time_utc="not-a-time")],
    }
    no_usage = copy.deepcopy(base)
    no_usage["gpu_usage"] = {"available": False, "reason": ""}
    contention = copy.deepcopy(base)
    contention["gpu_usage"] = {
        "available": True, "contention_detected": True, "background_consumers": [{"process": "obs64.exe"}], "top": [],
    }
    extra_actions = copy.deepcopy(base)
    # A manual graphics comparison needs measured overuse, not just a tier.
    extra_actions["quality_budget"].update(
        budget_basis="local_budget", peak_used_mb=9000, budget_mb=8000, over_budget_ratio=1.125,
    )
    extra_actions["actions"] = build_actions(extra_actions, extra_actions["triage"])
    extra_actions["actions"]["items"] += [
        {"kind": "gui", "title": "未标注风险", "why": "w", "risk": "", "gui": {"uri": "ms-settings:display-advanced"}, "verify": [], "rollback": [], "notes": []},
        {"kind": "manual", "title": "高风险", "why": "w", "risk": "high", "verify": [], "rollback": [], "notes": []},
    ]
    bare_tier = copy.deepcopy(base)
    bare_tier["device_card"] = {
        "available": True, "summary_line": "仅知内存 16GB", "device_rows": [], "spec_rows": [], "tier": {},
    }
    adjusted_tier = copy.deepcopy(base)
    adjusted_tier["device_card"]["tier"].update({
        "confirmation_label": None,
        "adjustments": [{"label": "阴影质量", "from": "极致", "to": "高"}],
        "stability_candidates": [{"title": "关闭光线追踪对照", "detail": "先对照", "verify": "复跑", "rollback": "改回"}],
    })
    unconfirmed = copy.deepcopy(base)
    official = unconfirmed["official_verification"]
    official["status_label"] = None
    official["retrieved_at"] = None
    official["online_known_issues"] = [{
        "title": "特定区域场景问题", "status": "acknowledged_in_statement", "fixed_in_version": None,
        "source_url": "https://infinitynikki.nuanpaper.com/news/1183",
    }]
    official["sources"][0]["title"] = None
    official["sources"][0]["content_access"] = "snippet"
    # The tier-source table (not the source index) falls back to a default title.
    as_dict(official.get("tier_source"))["title"] = None

    def triaged(symptom, hint, answers):
        variant = copy.deepcopy(base)
        variant["triage"] = triage_planner.refine(triage_planner.plan(symptom, hint, answers, False), variant)
        return variant

    no_verification = copy.deepcopy(base)
    no_verification["triage"]["hypotheses"][0]["verification"] = []
    return {
        "offline_sources": offline,
        "no_gpu_usage": no_usage,
        "gpu_contention": contention,
        "extra_actions": extra_actions,
        "bare_tier": bare_tier,
        "adjusted_tier": adjusted_tier,
        "unconfirmed_official": unconfirmed,
        "default_branch": triaged(None, None, None),
        "hint_branch": triaged(None, next(iter(BRANCHES["gpu_timeout"]["keywords"])), None),
        "answer_branch": triaged(None, None, _routing_answer()),
        "no_verification_steps": no_verification,
    }


def _id_positions(text: str) -> dict[str, int]:
    return {match.group(1): match.start() for match in re.finditer(r'id="([a-z0-9-]+)"', text)}


class _DocParser(LinkAudit):
    """Inspect markup separately from inert log text and collect the default disclosure state."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.script: list[str] = []
        self.style: list[str] = []
        self.visible: list[str] = []
        self._raw = None
        self._closed: list[bool] = []
        self._in_summary = False
        self.feed(text)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        super().handle_starttag(tag, attrs)
        props = dict(attrs)
        self.tags.append((tag, props))
        if tag in ("script", "style"):
            self._raw = tag
        elif tag == "details":
            self._closed.append("open" not in props)
        elif tag == "summary":
            self._in_summary = True

    def handle_endtag(self, tag: str) -> None:
        super().handle_endtag(tag)
        if tag == self._raw:
            self._raw = None
        elif tag == "details":
            self._closed.pop()
        elif tag == "summary":
            self._in_summary = False

    def handle_data(self, data: str) -> None:
        if self._raw == "script":
            self.script.append(data)
        elif self._raw == "style":
            self.style.append(data)
        elif not any(self._closed[:-1] if self._in_summary else self._closed):
            self.visible.append(data)

    def by_class(self, name: str) -> list[dict]:
        return [attrs for _, attrs in self.tags if name in (attrs.get("class") or "").split()]


def _markup_violations(text: str) -> list[str]:
    """Self-containment audit: external resources, network-capable script, event handlers, stray inline styles."""
    doc = _DocParser(text)
    problems = doc.link_errors()
    ids = [attrs["id"] for _, attrs in doc.tags if "id" in attrs]
    if len(ids) != len(set(ids)):
        problems.append("页面 id 重复")
    anchors = {f"#{target}" for target in ids if target}
    for tag, attrs in doc.tags:
        if tag in ("iframe", "link", "img", "object", "embed", "base", "video", "audio", "source"):
            problems.append(f"外部资源标签 <{tag}>")
        if "src" in attrs:
            problems.append(f"<{tag} src>")
        if (attrs.get("href") or "").startswith("#") and attrs["href"] not in anchors:
            problems.append(f"<{tag} href> 不是有效的页内锚点：{attrs['href']}")
        if "http-equiv" in attrs:
            problems.append("<meta http-equiv>")
        for name in attrs:
            if tag == "a" and name in ("target", "rel"):  # Checked by LinkAudit.
                continue
            if tag == "rect" and name in ("width", "height", "x", "y", "rx", "ry"):
                continue
            if tag == "th" and name == "scope" and attrs[name] == "col":
                continue
            if tag == "td" and name == "data-label" and attrs[name]:
                continue
            if tag == "svg" and name == "preserveaspectratio" and attrs[name] == "none":
                continue
            if tag == "svg" and name == "data-metric" and attrs[name] in (
                    "crashes", "retests", "sample_fps", "display_fps", "vram_mb"):
                continue
            if name.startswith("on") or name not in _ALLOWED_ATTRS:
                problems.append(f"非法属性 {name}")
        style = attrs.get("style")
        if style is not None:
            match = _STYLE_RE.fullmatch(style)
            if not match or float(match.group(1)) > 100:
                problems.append(f"内联样式只能是 0–100% 的几何值：style={style!r}")
    script = "\n".join(doc.script)
    problems += [f"脚本含危险操作：{token}" for token in _UNSAFE_SCRIPT_RE.findall(script)]
    problems += [f"样式含外部资源：{token}" for token in _EXTERNAL_CSS_RE.findall("".join(doc.style))]
    return problems


class TestDecisionView(unittest.TestCase):
    def setUp(self):
        self.report = {
            "analysis": {
                "cause": "Crash-time allocation failed.", "basis": ["The log records a memory error.", "Two sources agree."],
                "limitations": ["The application that triggered it is unknown."],
                "confidence": "medium", "status": "likely", "direction": "Compare with the next run.",
            },
            "repair_plan": {
                "schema_version": "repair_plan.v3", "status": "pending", "approval_prompt": "执行全部 A 项",
                "approval_example": "执行 A1",
                "agent": [
                    {"code": "A1", "title": "Check memory", "status": "pending", "kind": "check",
                     "risk": "low", "why": "Inspect pressure", "impact": "Reads local counters",
                     "steps": ["Sample once"], "verify": ["Check readings"], "rollback": ["No change"]},
                    {"code": "A2", "title": "Compare results", "status": "pending", "kind": "check", "risk": "low"},
                ],
                "manual": [
                    {"code": "U1", "title": "Close one app", "kind": "manual", "risk": "low",
                     "manual_reason": "You choose which app", "steps": ["Save first"], "impact": "Work pauses"},
                ],
            },
        }

    def test_default_view_separates_conclusion_agent_manual_and_confirmation(self):
        out = render_html_report(self.report)
        ids = _id_positions(out)
        self.assertEqual([k for k in ids if k in ("player", "analysis", "agent-plan", "manual-plan", "professional")],
                         ["player", "analysis", "agent-plan", "manual-plan", "professional"])
        modes = _DocParser(out).by_class("mode-toggle")
        self.assertEqual([attrs["id"] for attrs in modes if "checked" in attrs], ["mode-player"])
        self.assertEqual({attrs["type"] for attrs in modes}, {"radio"})
        player = out[ids["player"]:ids["professional"]]
        self.assertEqual(player.count("<section "), 3)
        visible = "".join(_DocParser(player).visible)
        for value in ("分析结论", self.report["analysis"]["cause"], self.report["analysis"]["basis"][0],
                      "AI 可以帮你做的", "需要你操作的", "执行 A1",
                      "回到对话", "尚未执行", "Check memory", "A2", "Close one app", "U1", "You choose which app",
                      "Reads local counters", "低风险"):
            self.assertIn(value, visible)
        self.assertNotIn("U1", out[ids["agent-plan"]:ids["manual-plan"]])
        for value in ("Sample once", "Check readings", "No change", "Save first"):
            self.assertIn(value, player)
        self.assertNotIn("candidate_reference_only", player)
        self.assertNotIn("<form", out)
        self.assertEqual(_markup_violations(out), [])

    def test_no_agent_or_finished_run_cannot_offer_stale_approval(self):
        for state in ("unavailable", "completed", "stopped"):
            with self.subTest(state=state):
                rep = copy.deepcopy(self.report)
                plan = rep["repair_plan"]
                plan["status"] = state
                if state == "unavailable":
                    plan["agent"] = []
                else:
                    plan["agent"][0].update(status="succeeded", result="Check complete")
                    plan["agent"][1].update(status="skipped", result="Unapproved")
                out = render_html_report(rep)
                self.assertNotIn(plan["approval_prompt"], out)
                self.assertFalse(_DocParser(out).by_class("copy-phrase"))
                self.assertIn("AI 可以帮你做的", out)
                if state == "unavailable":
                    self.assertIn("无需确认", out)
                else:
                    for value in ("A1", "Check complete", "A2", "已跳过", "Unapproved"):
                        self.assertIn(value, out)

    def test_preview_confirmation_is_scoped_and_all_inserted_text_is_escaped(self):
        plan = self.report["repair_plan"]
        plan["status"] = "active"
        plan["agent"][0].update(status="waiting_confirmation", confirmation_prompt="Confirm this preview", result=_XSS)
        self.report.update(sample_note=_XSS, follow_up={"summary": _XSS, "next_step": "Retest later"})
        self.report["analysis"]["cause"] = _XSS
        plan["manual"][0]["url"] = _XSS
        out = render_html_report(self.report, lang="en")
        self.assertNotIn(plan["approval_prompt"], out)
        self.assertIn("Confirm this preview", out)
        self.assertIn("Retest later", out)
        self.assertNotIn(_XSS, out)
        self.assertGreaterEqual(out.count(html.escape(_XSS)), 5)
        self.assertEqual(_markup_violations(out), [])


class TestHtmlOverviewDesign(unittest.TestCase):
    def test_offline_history_reports_keep_table_headers_and_safe_chart_markup(self):
        samples = Path(__file__).resolve().parents[2] / "evidence" / "quality-review"
        if not samples.is_dir():
            self.skipTest("验收样例不在当前目录结构中")
        for name in ("health-history", "health-history-en"):
            with self.subTest(sample=name):
                text = (samples / f"{name}.html").read_text(encoding="utf-8")
                self.assertIn('data-metric="crashes"', text)
                self.assertEqual(text.count("<table"), text.count('<div class="table-wrap"><table>'))
                self.assertEqual(text.count("<th "), text.count('<th scope="col">'))
                self.assertEqual(text.count("<td "), text.count('<td data-label="'))
                self.assertEqual(_markup_violations(text), [])
        for snippet in ('<div scope="col"></div>', '<th scope="other"></th>', '<p data-label="A"></p>',
                        '<svg data-metric="private"></svg>', '<svg preserveAspectRatio="other"></svg>',
                        '<td data-label="A" onclick="fn()"></td>'):
            self.assertTrue(_markup_violations(snippet), snippet)

    @classmethod
    def setUpClass(cls) -> None:
        cls.report = _rich_report()
        cls.zh = render_html_report(cls.report, lang="zh-CN")
        cls.en = render_html_report(cls.report, lang="en")

    def assert_current_theme(self, out: str) -> None:
        """The same static assets in every document, with no injected script or style body."""
        doc = _DocParser(out)
        self.assertEqual([name for name, _ in doc.tags if name in ("style", "script")], ["style", "script"])
        self.assertEqual("".join(doc.style), CSS)
        self.assertEqual("".join(doc.script), JS)

    def test_markup_audit_catches_planted_violations(self):
        """反例：审计器本身必须能抓到外链资源、网络脚本、事件属性与越界内联样式。"""
        broken = (
            '<meta http-equiv="refresh" content="0"><img src="http://x/y.png">'
            '<a href="https://x">z</a><p onclick="alert(1)" style="color:red">t</p>'
            "<script>fetch('https://x'); window.open('about:blank')</script>"
        )
        # meta refresh (tag rule + unknown attr) 2, img (tag + src + unknown attr) 3, outbound href 1,
        # p (onclick + style) 2, script tokens (fetch, window.open, https) 3.
        self.assertEqual(len(_markup_violations(broken)), 11)
        self.assertEqual(_markup_violations('<div class="a" style="width:40%"></div>'), [])
        for snippet in (
            '<style>@IMPORT "theme.css";</style>', '<style>@font-face{font-family:bad}</style>',
            '<style>p{background:URL(//cdn/x)}</style>', '<script>fetch ("/")</script>',
            '<script>new Image()</script>', '<script>el.innerHTML = value</script>',
            '<a href="#missing">x</a>', '<p id="a"></p><p id="a"></p>', '<span style="left:101%"></span>',
        ):
            with self.subTest(snippet=snippet):
                self.assertTrue(_markup_violations(snippet))
        self.assertEqual(_markup_violations('<code>fetch("http://x") url(http://x) @import</code>'), [])

    def test_professional_view_blocks_follow_the_narrative(self):
        """专业模式沿用排名、证据链、设备、假设、原始动作和下钻明细，中英文一致。"""
        for lang, out in (("zh-CN", self.zh), ("en", self.en)):
            with self.subTest(lang=lang):
                positions = _id_positions(out)
                missing = [key for key in ("overview", *_NARRATIVE_ORDER) if key not in positions]
                self.assertEqual(missing, [], "缺少区块 id")
                ranks = [positions[key] for key in _NARRATIVE_ORDER]
                self.assertEqual(ranks, sorted(ranks), f"区块顺序应为 {_NARRATIVE_ORDER}")
                self.assertLess(positions["overview"], positions["top3"])
                self.assertGreater(positions["scope"], positions["official-verification"])
                head = out[positions["professional"]:positions["top3"]]
                self.assertEqual(head.count('class="report-head"'), 1)
                self.assertEqual(head.count('class="metrics"'), 1)
                self.assertNotIn('class="kpis"', head)
                lead = self.report["crash_classification"]["leading_dimension"]
                evidence = self.report["crash_evidence"]
                for value in ("极致档", tr(lang, f"dim.{lead}"), len(evidence["signatures"]), len(evidence["timeline"])):
                    self.assertIn(f"<dd>{html.escape(str(value))}</dd>", head)
                top = out[positions["top3"]:positions["evidence"]]
                visible = "".join(_DocParser(top).visible)
                for rank, item in enumerate(self.report["top_reasons"][:3], 1):
                    self.assertNotIn(html.escape(item["title"], quote=True), head)
                    self.assertIn(item["title"], visible)
                    row = top.split(f'data-rank="{rank}"', 1)[1].split("</article>", 1)[0]
                    row_summary = "".join(_DocParser(row).visible)
                    self.assertIn(item["title"], row_summary)
                    self.assertIn(f'{item["score"]}/100', row_summary)
                    confidence = tr(lang, "confidence." + item["confidence"])
                    self.assertIn(f'{tr(lang, "html.label.confidence")} {confidence}', row_summary)
                    for excerpt in item["evidence"]:
                        self.assertNotIn(excerpt, visible)
                self.assertNotIn(self.report["top_reasons"][3]["title"], visible)
                self.assertIn(html.escape(self.report["top_reasons"][3]["title"]), top)
                summary = "".join(_DocParser(out[positions["device"]:positions["official-verification"]]).visible)
                self.assertIn("极致档", summary)
                self.assertIn(self.report["device_card"]["summary_line"], summary)
                self.assertIn(tr(lang, "html.triage.pending"), summary)
                self.assertNotIn("pending_verification", summary)
                self.assertIn(self.report["triage"]["hypotheses"][0]["label"], summary)
                self.assertIn(tr(lang, "html.actions.reference"), summary)
                self.assertNotIn("candidate_reference_only", summary)
                self.assertIn(self.report["actions"]["items"][0]["title"], summary)

    def test_tail_blocks_share_the_row_however_many_there_are(self):
        """正常 + 边界：设备 / 分诊 / 动作同处一个自适应行，只有两块时均分整行而不留空列。"""
        self.assertRegex(CSS, r"\.overview-tail\{[^}]*repeat\(auto-fit,minmax\(\d+px,1fr\)\)", "尾行列数应按实际块数自适应")
        self.assertNotIn(".block-triage,.block-actions{grid-column", CSS, "尾行块不应写死列宽")
        self.assertRegex(
            CSS,
            r"(?s)@media\s*\(max-width:\d+px\)\{.*?\.overview-tail\{[^}]*grid-template-columns:minmax\(0,1fr\)",
            "窄屏尾行应回落单列",
        )
        without_actions = copy.deepcopy(self.report)
        without_actions["actions"] = {"items": []}
        without_triage = copy.deepcopy(self.report)
        without_triage.pop("triage")
        layouts = (
            ("three", self.report, ("device", "triage", "actions")),
            ("device+triage", without_actions, ("device", "triage")),
            ("device+actions", without_triage, ("device", "actions")),
        )
        for label, report, expected in layouts:
            for lang in ("zh-CN", "en"):
                with self.subTest(layout=label, lang=lang):
                    out = render_html_report(report, lang=lang)
                    self.assertEqual(out.count('class="overview-tail"'), 1)
                    tail = out.index('class="overview-tail"')
                    self.assertLess(out.index('id="evidence"'), tail, "尾行应排在结论与证据链之后")
                    self.assertLess(out.index('id="overview"'), tail, "尾行必须留在维度筛选作用域内")
                    present = tuple(key for key in ("device", "triage", "actions") if f'id="{key}"' in out)
                    self.assertEqual(present, expected)
                    self.assertLess(tail, out.index(f'id="{expected[0]}"'))
                    self.assertEqual(out.count('class="tail-summary"'), len(expected))
                    self.assertEqual(out.count('<details class="tail-details">'), len(expected))
                    self.assertEqual(out.count("<div"), out.count("</div>"), "尾行容器未闭合")
                    self.assertEqual(_markup_violations(out), [])

    def test_timeline_labels_clear_the_edge_markers(self):
        """泳道与时间轴共用同一标签列，列间距大于节点外伸宽度，0% / 100% 节点不压标签。"""
        def columns(rule: str) -> tuple[str, int]:
            match = re.search(re.escape(rule) + r"\{[^}]*?grid-template-columns:([^;}]*);[^}]*?gap:(\d+)px", CSS)
            self.assertIsNotNone(match, f"缺少 {rule} 规则")
            return match.group(1), int(match.group(2))

        lane, axis = columns(".lane"), columns(".tl-axis")
        self.assertEqual(lane, axis, "时间轴刻度必须与泳道轨道对齐")
        # 点击区域以时间坐标为中心，轨道两端均要留出半个节点的宽度。
        geometry = re.search(r"\.tl-mark\{[^}]*?width:(\d+)px;[^}]*?margin-left:-(\d+)px", CSS)
        self.assertIsNotNone(geometry, "缺少 .tl-mark 几何规则")
        width, overhang = map(int, geometry.groups())
        self.assertEqual(width, 2 * overhang)
        self.assertGreaterEqual(lane[1], overhang + 4, "列间距不足以让首末节点避开标签")

    def test_wide_content_stays_inside_the_page(self):
        """宽内容不得撑宽页面：表格在卡片内横向滚动；列表与段落里的裸 URL、长路径可断行。"""
        self.assertRegex(CSS, r"\.table-wrap\{[^}]*overflow-x:auto")
        breakable = [m.group(1) for m in re.finditer(r"([^{}\n]+)\{[^}]*overflow-wrap:anywhere", CSS)]
        for tag in ("li", "p"):
            selectors = {name.strip() for rule in breakable for name in rule.split(",")}
            self.assertIn(tag, selectors, f"<{tag}> 内的长串应可断行")
        for label, out in (("rich", self.zh), ("en", self.en), ("none", render_html_report(None))):
            with self.subTest(report=label):
                self.assertEqual(out.count("<table"), out.count('<div class="table-wrap"><table'))
                self.assertEqual(out.count("</table></div>"), out.count("<table"))

    def test_evidence_chain_renders_from_existing_data(self):
        """正常：泳道时间线、事件列表、聚合簇与归并签名全部来自 crash_evidence，原文不改写。"""
        evidence = self.report["crash_evidence"]
        valid_nodes = [node for node in evidence["timeline"] if not str(node["time_utc"]).startswith("not-a-")]
        self.assertEqual(self.zh.count('class="tl-mark'), len(valid_nodes))
        lanes = _DocParser(self.zh).by_class("lane")
        self.assertEqual({a["data-source"] for a in lanes if "data-source" in a}, set(evidence["sources_summary"]))
        for kind in ("ue_log", "crash_context", "wer", "event_log", "kernel_power_41"):
            self.assertIn(f'data-kind="{kind}"', self.zh)
        self.assertEqual(self.zh.count('class="sig-card"'), len(evidence["signatures"]))
        self.assertEqual(self.zh.count('class="cluster-chip'), len(evidence["clusters"]))
        for signature in evidence["signatures"]:
            self.assertIn(f'class="sig-card" data-dim="{signature["category"]}"', self.zh)
            for excerpt in signature["excerpts"]:
                self.assertIn(html.escape(excerpt, quote=True), self.zh)
            for detail in signature["sources_detail"]:
                self.assertIn(html.escape(detail["source_label"], quote=True), self.zh)
                self.assertIn(html.escape(detail["source_path"], quote=True), self.zh)
        # Every node stays in the event list verbatim, including the one with an unusable timestamp.
        for node in evidence["timeline"]:
            self.assertIn(html.escape(node["summary"], quote=True), self.zh)
        for url in (s["source_link_url"] for s in evidence["signatures"] if s.get("source_link_url")):
            self.assertIn(html.escape(url, quote=True), self.zh)
            self.assertNotIn('href="' + html.escape(url, quote=True), self.zh)

    def test_timeline_only_uses_explicit_signature_links(self):
        """同源或同刻的事件不能推断维度。非法时间保留原文，缺失映射的上下文不可被筛掉。"""
        report = copy.deepcopy(self.report)
        evidence = report["crash_evidence"]
        nodes = evidence["timeline"]
        # A duplicate rule with conflicting categories and a context-only node cannot identify a cause.
        evidence["signatures"].append(dict(evidence["signatures"][1], category="init_failure"))
        nodes.extend([
            dict(nodes[0], summary="未知规则", signature_rule_id="unknown"),
            dict(nodes[0], summary="缺少规则", signature_rule_id=None),
            dict(nodes[0], summary="冲突规则", signature_rule_id="gpu_driver_kernel_module"),
            dict(nodes[0], summary="仅作上下文", kind="kernel_power_41"),
            dict(nodes[0], summary="同刻不同维度", signature_rule_id="low_free_ram_pressure"),
        ])
        mapping = {"ue_gpucrash_context_marker": "gpu_crash", "low_free_ram_pressure": "resource_exhaustion"}
        for lang in ("zh-CN", "en"):
            out = render_html_report(report, lang=lang)
            doc = _DocParser(out)
            rows = [attrs for tag, attrs in doc.tags if tag == "li" and (attrs.get("id") or "").startswith("event-")]
            marks = {attrs.get("href"): attrs for attrs in doc.by_class("tl-mark")}
            self.assertEqual(len(rows), len(nodes))
            self.assertEqual(len(marks), len(nodes) - 1)
            self.assertEqual(len(marks), len(doc.by_class("tl-mark")), "同刻节点应分别链接至原文")
            for row, node in zip(rows, nodes):
                with self.subTest(lang=lang, event=row["id"]):
                    row_text = out.split(f'id="{row["id"]}"', 1)[1].split("</li>", 1)[0]
                    self.assertIn(html.escape(node["summary"], quote=True), row_text)
                    dim = None if node["kind"] == "kernel_power_41" else mapping.get(node["signature_rule_id"])
                    self.assertEqual(row.get("data-dim"), dim)
                    self.assertEqual(row.get("data-dim-mode"), "hide" if dim else None)
                    mark = marks.get("#" + row["id"])
                    if node["time_utc"].startswith("not-a-"):
                        self.assertIsNone(mark)
                        continue
                    self.assertIsNotNone(mark)
                    self.assertEqual(mark.get("data-dim"), dim)
                    self.assertEqual(mark.get("data-dim-mode"), "highlight" if dim else None)
                    self.assertIn(node["summary"], mark["aria-label"])
                    self.assertIn(node["time_utc"], mark["aria-label"])
                    if node["time_utc"] == nodes[0]["time_utc"]:
                        self.assertEqual(mark["style"], "left:0%")
            self.assertEqual(_markup_violations(out), [])

    def test_utc_labels_and_verbatim_details(self):
        """时间轴统一至 UTC，事件列表保留原始时区和换行，转储模块列表不截断。"""
        report = copy.deepcopy(self.report)
        evidence = report["crash_evidence"]
        stamp = "2026-12-15T03:12:34+08:00"
        summary = "GPU  Crash\n  <raw> & details"
        evidence["timeline"] = [dict(evidence["timeline"][0], time_utc=stamp, summary=summary)]
        modules = [f"lib-{n}.dll" for n in range(8)]
        evidence["dumps_metadata"]["structure"]["items"][0]["top_modules"] = modules
        for lang in ("zh-CN", "en"):
            out = render_html_report(report, lang=lang)
            self.assertIn("2026-12-14 19:12:34", out.split('class="tl-axis"', 1)[1].split("</div>", 1)[0])
            listing = out.split('class="tl-list"', 1)[1].split("</ol>", 1)[0]
            self.assertIn(stamp, listing)
            self.assertIn(html.escape(summary), listing)
            self.assertIn("white-space:pre-wrap", CSS)
            for module in modules:
                self.assertIn(module, out)

    def test_reference_tier_is_distinct_from_an_official_gpu_match(self):
        report = copy.deepcopy(self.report)
        tier = report["device_card"]["tier"]
        for basis in ("vram_reference", "settings_reference"):
            tier.update(basis=basis, confirmation_label="参考对照（需结合现场复核）")
            for lang in ("zh-CN", "en"):
                out = render_html_report(report, lang=lang)
                header = out.split('<dl class="metrics">', 1)[1].split("</dl>", 1)[0]
                self.assertNotIn(tr(lang, "card.tier_recommended"), header)
                self.assertIn(tr(lang, "html.reference_tier"), header)
                self.assertIn(tier["official_tier_label"], header)
                self.assertIn(tier["confirmation_label"], out)
                self.assertIn(tr(lang, "card.tier_recommended"), self.en if lang == "en" else self.zh)

    def test_details_start_closed_and_keep_their_headings(self):
        """首屏不陈列附表，关闭脚本时仍可通过原生折叠查看每个明细区。"""
        for out in (self.zh, self.en):
            doc = _DocParser(out)
            folds = doc.by_class("detail-fold")
            self.assertEqual(len(folds), len(doc.by_class("detail")))
            self.assertTrue(folds)
            self.assertFalse(any("open" in attrs for attrs in folds))
            for section in doc.by_class("detail"):
                body = out.split(f'id="{section["id"]}"', 1)[1].split("</section>", 1)[0]
                self.assertRegex(body, r'^>\s*<details class="detail-fold">\s*<summary>\s*<h2>')
            visible = "".join(doc.visible)
            for entry in self.report["crash_evidence"]["timeline"]:
                self.assertNotIn(entry["summary"], visible)
            for action in self.report["actions"]["items"]:
                if action.get("argv"):
                    self.assertNotIn(" ".join(action["argv"]), visible)

    def test_filter_scope_keeps_ranking_and_includes_classification(self):
        """筛选保留全局排名，关联明细过滤，分类行也在筛选作用域内。"""
        for out in (self.zh, self.en):
            doc = _DocParser(out)
            self.assertEqual([tag for tag, attrs in doc.tags if "data-dim-scope" in attrs], ["main"])
            main = out.split("<main", 1)[1].split("</main>", 1)[0]
            self.assertIn('id="overview"', main)
            self.assertIn('id="classification"', main)
            self.assertEqual(
                [attrs for _, attrs in _DocParser(main).tags if "data-dim-mode" in attrs],
                [attrs for _, attrs in doc.tags if "data-dim-mode" in attrs],
            )
            buttons = [attrs for tag, attrs in doc.tags if tag == "button" and "data-dim" in attrs]
            self.assertEqual([a["data-dim"] for a in buttons if a["aria-pressed"] == "true"], ["all"])
            for rank, attrs in enumerate(doc.by_class("rank-row")[:3], 1):
                self.assertEqual(attrs["data-rank"], str(rank))
                self.assertEqual(attrs.get("data-dim"), self.report["top_reasons"][rank - 1]["primary_category"])
                self.assertEqual(attrs.get("data-dim-mode"), "highlight")
            for name in ("sig-card", "cls-row"):
                rows = doc.by_class(name)
                self.assertTrue(rows)
                self.assertTrue(all(r.get("data-dim") and r.get("data-dim-mode") == "hide" for r in rows))
            empty = {a["data-empty"] for _, a in doc.tags if "data-empty" in a and "hidden" in a}
            self.assertEqual(empty, {"classification", "events", "signatures"})
            self.assertEqual({a["data-filter-list"] for _, a in doc.tags if "data-filter-list" in a}, empty)
            self.assertFalse(any("hidden" in attrs for _, attrs in doc.tags if "data-dim-mode" in attrs))

    def test_dimension_filter_leaves_no_orphan_cards(self):
        """边界：数据里出现的每个维度都有筛选按钮；按钮数 = 全部 + 维度数。"""
        chips = re.findall(r'<button type="button" data-dim="([^"]*)"', self.zh)
        self.assertEqual(chips[0], "all")
        self.assertEqual(len(chips), len(set(chips)), "筛选维度重复")
        for dim in (*CATEGORY_ORDER, "environment"):
            self.assertIn(dim, chips, f"{dim} 缺少筛选按钮")
        used = set(re.findall(r' data-dim="([^"]*)"', self.zh)) - {"all", ""}
        self.assertEqual(sorted(used - set(chips)), [], "这些维度的卡片在除「全部」外的任何筛选下都不可见")
        self.assertEqual(self.zh.count('<button type="button" data-dim='), len(chips))
        self.assertEqual(_markup_violations(self.zh), [])

    def test_self_contained_and_offline(self):
        """单文件无外部资源或联网脚本，只有「关于」可由玩家主动打开固定外链。"""
        cases = (("rich-zh", self.zh), ("rich-en", self.en), ("none", render_html_report(None)), ("empty", render_html_report({})))
        for label, out in cases:
            with self.subTest(report=label):
                self.assert_current_theme(out)
                self.assertEqual(_markup_violations(out), [])
                for marker in ('src="http', "<iframe", "<link ", "<script src"):
                    self.assertNotIn(marker, out)

    def test_every_new_view_escapes_its_input(self):
        """异常：新视图的每个动态字段都被转义后才输出，载荷确实被渲染（而不是被丢弃）。"""
        for out in (self.zh, self.en):
            self.assertNotIn("<script>alert", out)
            self.assertNotIn("<img src=x", out)
            self.assertNotIn('onmouseover="alert', out)
            self.assertIn("&lt;script&gt;alert(", out)
            self.assertIn(html.escape(_XSS_ATTR, quote=True), out)
            self.assertIn(html.escape("<b>", quote=True), out)
            self.assertGreaterEqual(out.count("&lt;img src=x onerror=alert(1)&gt;"), 3)

    def test_filter_and_timeline_attributes_escape_untrusted_values(self):
        """维度、来源和摘要中的引号、资源标记及伪脚本必须作为原文安全呈现。"""
        report = copy.deepcopy(self.report)
        evidence = report["crash_evidence"]
        evidence["signatures"][0]["category"] = _XSS_ATTR
        node = evidence["timeline"][0]
        node["kind"] = _XSS_ATTR
        node["summary"] = _XSS_ATTR + "\n</style></script> " + _XSS_IMG + " & 原始日志  " * 100
        for lang in ("zh-CN", "en"):
            out = render_html_report(report, lang=lang)
            self.assert_current_theme(out)
            self.assertEqual(_markup_violations(out), [])
            self.assertIn(html.escape(node["summary"], quote=True), out)
            self.assertIn(f'data-dim="{html.escape(_XSS_ATTR, quote=True)}"', out)
            self.assertNotIn('onmouseover="alert', out)

    def test_triage_score_is_escaped(self):
        """缺陷复现：分诊表的 score 曾被未转义直接拼进 HTML。"""
        report = copy.deepcopy(self.report)
        report["triage"]["hypotheses"][0]["score"] = _XSS_IMG
        out = render_html_report(report)
        self.assertNotIn("<img src=x", out)
        self.assertIn("&lt;img src=x onerror=alert(1)&gt;", out)

    def test_evidence_is_complete_and_verbatim(self):
        """正常：证据摘录、候选动作、命中信号与候选假设逐条出现，不再截断。"""
        for item in self.report["top_reasons"]:
            for excerpt in item["evidence"]:
                self.assertIn(html.escape(excerpt, quote=True), self.zh)
            for action in item["actions"]:
                self.assertIn(html.escape(action, quote=True), self.zh)
        self.assertEqual(self.zh.count('class="rank-row"'), len(self.report["top_reasons"]))
        gpu_signals = self.report["crash_classification"]["dimensions"]["gpu_crash"]["matched_signals"]
        self.assertGreaterEqual(len(gpu_signals), 4, "夹具本身应包含 4 条以上命中信号")
        for dimension in self.report["crash_classification"]["dimensions"].values():
            for signal in dimension["matched_signals"]:
                self.assertIn(html.escape(signal, quote=True), self.zh)
        hypotheses = self.report["triage"]["hypotheses"]
        self.assertGreater(len(hypotheses), 4, "夹具本身应包含 4 条以上候选假设")
        self.assertEqual(self.zh.count('class="hyp-row"'), len(hypotheses))
        for hypothesis in hypotheses:
            self.assertIn(html.escape(str(hypothesis["label"]), quote=True), self.zh)
            for step in hypothesis["verification"]:
                self.assertIn(html.escape(str(step), quote=True), self.zh)

    def test_both_languages_keep_verbatim_evidence_and_action_details(self):
        """切换界面语言不改变原始证据、参考命令、验证或回滚说明。"""
        evidence = self.report["crash_evidence"]
        for out in (self.zh, self.en):
            for signature in evidence["signatures"]:
                for excerpt in signature["excerpts"]:
                    self.assertIn(html.escape(excerpt, quote=True), out)
            for item in self.report["top_reasons"]:
                for excerpt in item["evidence"]:
                    self.assertIn(html.escape(excerpt, quote=True), out)
            for action in self.report["actions"]["items"]:
                for text in (action["title"], action["why"], *action["verify"], *action["rollback"], *action["notes"]):
                    self.assertIn(html.escape(text, quote=True), out)
                if action.get("argv"):
                    self.assertIn(html.escape(" ".join(action["argv"]), quote=True), out)

    def test_english_render_translates_the_new_views(self):
        """中英文各一份：新键族在 en 目录齐全、无中文残留，首屏键已渲染，条件键都能被某个数据状态触达，无键名裸露。"""
        en_catalog = load_catalog("en")
        zh_catalog = load_catalog("zh-CN")
        new_keys = sorted(key for key in en_catalog if key.startswith(_NEW_KEY_FAMILIES))
        self.assertGreater(len(new_keys), 100)
        self.assertEqual(new_keys, sorted(key for key in zh_catalog if key.startswith(_NEW_KEY_FAMILIES)))
        # Exercise every compact label in both languages, including the formatted labels
        # that a literal search for the catalog value cannot verify.
        reasons = self.report["top_reasons"]
        clusters = self.report["crash_evidence"]["clusters"]
        cross = sum(bool(cluster["cross_source"]) for cluster in clusters)
        counts = {
            "html.compact.more": [len(reasons) - 3],
            "html.compact.excerpts": [len(reason["evidence"]) for reason in reasons],
            "html.compact.cross": [cross],
            "html.compact.single": [len(clusters) - cross],
            "html.compact.triage.count": [len(self.report["triage"]["hypotheses"])],
            "html.compact.actions.count": [len(self.report["actions"]["items"])],
        }
        for lang, catalog, out in (("zh-CN", zh_catalog, self.zh), ("en", en_catalog, self.en)):
            compact = {k: v for k, v in catalog.items() if k.startswith("html.compact.")}
            self.assertEqual({k for k, v in compact.items() if "{" in v}, set(counts))
            for key, label in compact.items():
                for n in counts.get(key, [None]):
                    self.assertIn(html.escape(label.format(n=n)), out, f"{lang}: {key} 未按数据正确渲染")
            self.assertIsNone(_KEY_LEAK_RE.search(out))
        variants = list(_state_variants(self.report).values())
        renders = [self.en, *[render_html_report(variant, lang="en") for variant in variants]]
        # Report data stays verbatim (Chinese) in the English render, so a label that also occurs in
        # the payload cannot be told apart from data there.
        payload_text = "\n".join(json.dumps(item, ensure_ascii=False) for item in (self.report, *variants))
        for key in new_keys:
            en_value = html.escape(en_catalog[key], quote=True)
            self.assertNotRegex(en_catalog[key], r"[\u4e00-\u9fff]", f"en 目录不得残留中文：{key}")
            zh_value = zh_catalog[key]
            translatable = (
                zh_value != en_catalog[key] and len(zh_value) >= 8
                and not key.startswith(("dim.", "source.")) and zh_value not in payload_text
            )
            for out in renders:
                if translatable:
                    self.assertNotIn(html.escape(zh_value, quote=True), out, f"英文报告出现中文标签：{key}")
            if "{" in en_catalog[key]:
                continue
            professional = self.en.split('<div id="professional">', 1)[1]
            if key in _CONDITIONAL_KEYS:
                self.assertNotIn(en_value, professional, f"{key} 已在专业模式渲染，应从条件键清单移除")
            else:
                self.assertIn(en_value, professional, f"{key} 没有被专业视图渲染")
            self.assertTrue(any(en_value in out for out in renders), f"{key} 在任何数据状态下都没有被渲染（死键）")
        self.assertIn('lang="en"', self.en)
        for out in renders:
            self.assertEqual(_markup_violations(out), [])
            self.assertIsNone(_KEY_LEAK_RE.search(out), "存在未翻译的键名裸露")

    def test_degenerate_inputs_keep_the_layout_safe(self):
        """边界：单节点、同刻节点、非法时间戳、非数值得分、空结论、缺分诊/动作、空报告。"""
        base = self.report

        single = copy.deepcopy(base)
        single["crash_evidence"]["timeline"] = base["crash_evidence"]["timeline"][:1]
        self.assertEqual(render_html_report(single).count('style="left:50%"'), 1)

        same_instant = copy.deepcopy(base)
        same_instant["crash_evidence"]["timeline"] = [
            dict(node, time_utc="2026-12-10T02:00:00+00:00") for node in base["crash_evidence"]["timeline"][:3]
        ]
        self.assertEqual(render_html_report(same_instant).count('style="left:50%"'), 3)

        unusable = copy.deepcopy(base)
        unusable["crash_evidence"]["timeline"] = [dict(node, time_utc="not-a-time") for node in base["crash_evidence"]["timeline"]]
        out = render_html_report(unusable)
        self.assertNotIn('class="tl-mark', out)
        self.assertIn(html.escape(unusable["crash_evidence"]["timeline"][0]["summary"], quote=True), out)

        odd_scores = copy.deepcopy(base)
        odd_scores["top_reasons"][0]["score"] = _XSS_ATTR
        odd_scores["top_reasons"][1]["score"] = True
        odd_scores["triage"]["hypotheses"][0]["score"] = None
        out = render_html_report(odd_scores)
        self.assertEqual(_markup_violations(out), [])
        self.assertIn('style="width:0%"', out)

        sparse = copy.deepcopy(base)
        sparse["top_reasons"] = []
        sparse.pop("triage")
        sparse["actions"] = {"items": []}
        out = render_html_report(sparse)
        self.assertNotIn('id="triage"', out)
        self.assertNotIn('id="actions"', out)
        self.assertIn(tr("zh-CN", "html.label.empty"), out)
        self.assertIn('id="evidence"', out)

        for empty in (None, {}):
            out = render_html_report(empty, lang="en")
            self.assertIn("<!DOCTYPE html>", out)
            self.assertEqual(_markup_violations(out), [])

    def test_markdown_sections_follow_the_same_narrative(self):
        """Markdown 与 HTML 同序：章节顺序由 MD_SECTIONS 决定，编号连续，设备摘要行仍在顶部。"""
        from scripts.report_markdown_report import MD_SECTIONS, render_markdown_report

        for lang in ("zh-CN", "en"):
            with self.subTest(lang=lang):
                md = render_markdown_report(self.report, {}, lang)
                starts = []
                for number, (key, title_key) in enumerate(MD_SECTIONS, start=1):
                    title = tr(lang, title_key)
                    if lang == "en":
                        prefix = f"## {number}. "
                    else:
                        numeral = _CN_DIGITS[number - 1] if number <= 10 else "十" + _CN_DIGITS[number - 11]
                        prefix = f"## {numeral}、"
                    line = next((ln for ln in md.splitlines() if ln.startswith(prefix)), None)
                    self.assertEqual(line, prefix + title, f"{lang}: 第 {number} 节应为 {key}")
                    starts.append(md.index(line))
                    if key in ("top3", "evidence", "official_stance"):
                        self.assertRegex(md, rf"(?m)^### {number}\.1 ")
                self.assertEqual(starts, sorted(starts), "章节顺序与 MD_SECTIONS 不一致")
                self.assertEqual(len(set(starts)), len(starts))
        for key, value in load_catalog("zh-CN").items():
            if key.startswith("md.s"):
                self.assertNotRegex(value, r"^[一二三四五六七八九十]+、", f"{key} 的序号应由渲染器生成")

        md = render_markdown_report(self.report, {}, "zh-CN")
        rules = json.loads((_SKILL_ROOT / "assets" / "wording_rules.json").read_text(encoding="utf-8"))
        rule = rules["device_summary_position"]
        summary_line = self.report["device_card"]["summary_line"]
        line_no = next(i + 1 for i, ln in enumerate(md.splitlines()) if summary_line in ln)
        self.assertLessEqual(line_no, int(rule["summary_max_line"]), "设备摘要行应留在 Markdown 顶部")
        self.assertNotIn("先看这里", md)

    def test_acceptance_samples_follow_current_design(self):
        """守卫：仓库内的验收样例与当前渲染器同版。"""
        samples = _SKILL_ROOT.parent / "evidence" / "quality-review"
        if not (_SKILL_ROOT.parent / "tools" / "package_skill.py").exists() and not samples.exists():
            self.skipTest("验收样例不在当前目录结构中")
        for phase, included, absent, status in (
            ("P1", "triage", "actions", "尚未证实"),
            ("P3", "actions", "triage", "仅供参考"),
        ):
            path = samples / f"{phase}.html"
            with self.subTest(sample=path.name):
                self.assertTrue(path.is_file(), f"缺少验收样例 {path.name}")
                text = path.read_text(encoding="utf-8")
                self.assert_current_theme(text)
                positions = _id_positions(text)
                ids = ("player", "analysis", "agent-plan", "manual-plan", "professional",
                       "overview", "top3", "evidence", "device", included, "official-verification", "classification")
                self.assertEqual([k for k in positions if k in ids], list(ids))
                self.assertNotIn(absent, positions)
                doc = _DocParser(text)
                self.assertEqual(len(doc.by_class("rank-row")), 2)
                self.assertEqual(len(doc.by_class("tail-summary")), 2)
                self.assertEqual(len(doc.by_class("tail-details")), 2)
                self.assertIn(status, "".join(_DocParser(text[positions[included]:positions["official-verification"]]).visible))
                self.assertIn('<html lang="zh-CN">', text)
                self.assertIn("Nikki Doctor · 暖暖诊所", text)
                self.assertEqual(text.count("<table"), text.count('<div class="table-wrap"><table>'), "样例表格缺少滚动容器")
                for name in ("metrics", "report-head", "overview-tail", "detail-fold"):
                    self.assertTrue(doc.by_class(name), f"样例缺少 {name}")
                self.assertEqual(_markup_violations(text), [])


if __name__ == "__main__":
    unittest.main()
