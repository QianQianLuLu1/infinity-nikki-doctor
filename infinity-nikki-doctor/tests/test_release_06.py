"""Exercise the public reports with generated, offline examples and no system changes."""
from html.parser import HTMLParser
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from scripts.actions_approval import ApprovalError, approve_plan
from scripts.report_decision import cache_delivery, prepare_delivery
from scripts.report_html_report import render_html_report
from scripts.report_markdown_report import render_markdown_report
from scripts.validate import ValidationError


def samples():
    path = Path(__file__).resolve().parents[2] / "tools" / "render_samples.py"
    spec = importlib.util.spec_from_file_location("offline_examples", path)
    module = importlib.util.module_from_spec(spec)
    with patch.object(sys, "path", list(sys.path)):
        spec.loader.exec_module(module)
    return module


class Text(HTMLParser):
    """Read both modes, closed disclosures and accessible button labels."""
    def __init__(self, source):
        super().__init__()
        self.strings = []
        self.skip = False
        self.feed(source)
        self.close()
        self.value = " ".join(self.strings)

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip = True
        self.strings.extend(v for k, v in attrs if v and k in ("title", "aria-label", "alt"))

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = False

    def handle_data(self, text):
        if not self.skip and text.strip():
            self.strings.append(text.strip())


class Release06Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.generator = samples()
        with patch("scripts.report_decision.datetime", cls.generator.SampleClock):
            cls.reports = dict(cls.generator.examples())

    def test_both_views_describe_current_operations(self):
        self.assertGreaterEqual(len(self.reports), 38)
        for name, data in self.reports.items():
            with self.subTest(case=name):
                page = render_html_report(data)
                text = Text(page).value
                if name == "quality-profiles":
                    self.assertEqual(data["schema_version"], "quality_comparison.v1")
                    self.assertNotIn("repair_plan", data)
                    for tag in ('id="player"', 'id="professional"', 'class="version-table"'):
                        self.assertIn(tag, page)
                    for tag in ('id="agent-plan"', 'id="manual-plan"', 'class="copy-phrase"', 'id="retest-editor"'):
                        self.assertNotIn(tag, page)
                    self.assertIn("周末拍照", text)
                    self.assertIn("日常跑图", text)
                    continue
                for tag in ('id="player"', 'id="professional"', 'id="agent-plan"', 'id="manual-plan"'):
                    self.assertIn(tag, page)
                for stale in ("预览着色器缓存清理范围", "开始执行 Agent", "Start Agent actions",
                              "Agent 可执行的修复方案", "仅用户手动操作的修复方案", "M1 Dry-Run",
                              "场景提示标签辅助信号", "不单独定维", "loading_percent", "scene_transition",
                              "static_env_only", "repair_plan.v1", "CLEAN-", "RESTORE-"):
                    self.assertNotIn(stale, text)
                plan = data["repair_plan"]
                self.assertEqual(plan["schema_version"], "repair_plan.v3")
                if data["lang"] == "en":
                    self.assertIn("Summary", text)
                    self.assertIn("Technical", text)
                    self.assertNotIn("Professional mode", text)
                else:
                    self.assertIn("AI 可以帮你做的", text)
                    self.assertIn("需要你操作的", text)
                self.assertEqual('class="copy-phrase"' in page, bool(plan["agent"] and plan["status"] == "pending"))
                if plan["approval_prompt"]:
                    self.assertIn(plan["approval_prompt"], text)

    def test_performance_examples_and_history(self):
        self.assertIn("trace-line", render_html_report(self.reports["performance"]))
        self.assertIn("1% Low", render_html_report(self.reports["frames-en"]))
        self.assertEqual(self.reports["monitor"]["repair_plan"]["agent"][0]["id"], "monitor_check")
        self.assertEqual(len(self.reports["retests"]["comparison"]["rounds"]), 3)
        self.assertEqual(self.reports["wardrobe"]["triage"]["scenario"], "wardrobe")

    def test_standalone_cache_default_is_narrow_and_no_troubleshooting(self):
        data = cache_delivery("fresh")
        plan = data["repair_plan"]
        self.assertEqual(plan["agent"][0]["groups"], ["DirectX"])
        self.assertEqual(plan["agent"][0]["title"], "清理着色器缓存")
        self.assertEqual(plan["approval_prompt"], "执行 A1")
        for text in (Text(render_html_report(data)).value, render_markdown_report(data)):
            self.assertNotIn("闪退", text)
            self.assertNotIn("复测", text)
            self.assertIn("再次确认", text)
            self.assertNotIn("确认清理缓存 A1", text)
        with self.assertRaises(ValidationError):
            cache_delivery("empty", groups=[])
        readonly = cache_delivery("read", allow_write=False)
        self.assertEqual(readonly["repair_plan"]["manual"], [])
        self.assertEqual(readonly["repair_plan"]["agent"][0]["title"], "查看可清理的着色器缓存")
        self.assertNotIn("清理后", Text(render_html_report(readonly)).value)

    def test_older_report_is_readable_but_authorization_is_retired(self):
        data = self.reports["P1"]
        legacy = dict(data["repair_plan"], schema_version="repair_plan.v1",
                      approval_prompt="开始执行 Agent 可执行方案")
        old = dict(data, repair_plan=legacy)
        for text in (render_html_report(old), render_markdown_report(old)):
            self.assertIn(data["analysis"]["cause"], text)
            self.assertNotIn(legacy["approval_prompt"], text)
            self.assertNotIn('class="copy-phrase"', text)
        with self.assertRaises(ApprovalError):
            approve_plan(legacy, "执行 A1", current_plan_id=legacy["plan_id"])
        fresh = prepare_delivery(old)["repair_plan"]
        self.assertNotEqual(fresh["plan_id"], legacy["plan_id"])
        with self.assertRaises(ApprovalError):
            approve_plan(fresh, legacy["approval_prompt"], current_plan_id=fresh["plan_id"])

    def test_stops_apply_to_extra_actions_and_guides(self):
        data = self.generator.diagnose("system", extra_args=("--emit-actions",))
        self.assertFalse(data["repair_plan"]["agent"])
        self.assertFalse(data["actions"]["items"])
        self.assertEqual([r["card_id"] for r in data["guide_cards"]], ["system_support"])
        text = Text(render_html_report(data)).value
        self.assertIn("暂停复测", text)
        self.assertIn("WHEA", text)
        for s in ("再试一次原场景", "Steam 验证游戏文件", "在游戏里记下", "关闭光追后复测",
                  "核对最近的超频", "自行加压", "适配器规格", "执行 A1"):
            self.assertNotIn(s, text)

    def test_stability_feedback_changes_the_checks(self):
        report = self.reports["P1"]
        for key, include, exclude in (("power", "电源适配器", "XMP"), ("xmp", "XMP", "电源适配器"),
                                      ("undervolt", "降压", "温度限制"), ("cooling", "温度限制", "降压")):
            with self.subTest(key=key):
                data = prepare_delivery(report, observations={"stability": [key]})
                steps = next(x["steps"] for x in data["repair_plan"]["manual"] if x["id"] == "check_stability")
                self.assertIn(include, str(steps))
                self.assertNotIn(exclude, str(steps))

    def test_hang_and_loading_do_not_claim_a_graphics_failure(self):
        hang = self.reports["hang"]
        self.assertEqual(hang["analysis"]["status"], "observed")
        self.assertEqual(hang["repair_plan"]["agent"][0]["title"], "核对游戏无响应的记录")
        self.assertNotIn("重新启动游戏", str(hang["repair_plan"]))
        self.assertEqual(self.reports["loading"]["repair_plan"]["agent"], [])

    def test_english_player_instructions_leave_quotes_untouched(self):
        data = self.reports["english"]
        sample = "这是日志原文，不翻译"
        updated = dict(data, official_verification=dict(data["official_verification"], uncertainty_reasons=[sample]))
        page = render_html_report(updated)
        self.assertIn(sample, page)
        self.assertNotIn("查看启动器左下角", page)
        self.assertIn("Check that the version", page)
        self.assertIn("Run all AI actions", page)
