"""The illustrated paths stay local and reflect the exact scope and state of an action."""
import unittest

from scripts.report_html_decision import _step_card
from scripts.report_decision import cache_delivery
from scripts.report_html_report import render_html_report


class StepCardTests(unittest.TestCase):
    def test_preview_and_recovery_are_distinct(self):
        for lang in ("zh-CN", "en"):
            r = cache_delivery("preview", targets=["DirectX:D3DSCache"], allow_write=False, lang=lang)
            html = render_html_report(r)
            self.assertIn('class="step-map"', html)
            self.assertIn("仅查看" if lang == "zh-CN" else "View only", html)
            self.assertNotIn("备份并校验" if lang == "zh-CN" else "Back up and verify", html)
            restore = render_html_report(cache_delivery("restore", restore=True, lang=lang))
            self.assertIn("只补缺失" if lang == "zh-CN" else "Missing only", restore)
            self.assertNotIn('src="http', restore)

    def test_only_current_pending_steps_are_illustrated(self):
        item = cache_delivery("clean", groups=["DirectX"])["repair_plan"]["agent"][0]
        self.assertIn("备份并校验", _step_card(item, "zh-CN", "agent"))
        self.assertNotIn("step-map", _step_card(item, "zh-CN", "agent", current=False))
        for status in ("succeeded", "failed", "blocked", "cancelled", "skipped", "waiting_confirmation"):
            self.assertNotIn("step-map", _step_card(dict(item, status=status), "zh-CN", "agent"))

    def test_manual_path_is_specific_and_html_safe(self):
        base = {"id": "launcher_repair", "launcher": "steam", "title": "<script>", "steps": ["</figure>"]}
        steam = _step_card(base, "zh-CN", "manual")
        self.assertIn("Steam 库", steam)
        self.assertNotIn("<script>", steam)
        self.assertNotIn("Steam 库", _step_card(dict(base, launcher="official"), "zh-CN", "manual"))
        self.assertNotIn("step-map", _step_card(dict(base, id="unknown"), "zh-CN", "manual"))
        for change, title in (("texture_down", "贴图降一档"), ("rt_off", "核对光追")):
            self.assertIn(title, _step_card(dict(base, id="quality_tier_adjust", change=change), "zh-CN", "manual"))
        stop = _step_card(dict(base, id="system_support"), "zh-CN", "manual")
        self.assertIn("暂停游戏", stop)
        self.assertNotIn("复测", stop)
