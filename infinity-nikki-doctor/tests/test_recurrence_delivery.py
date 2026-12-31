"""Simulated, in-memory diagnosis and history. No profile, collection or dispatch."""
from copy import deepcopy
import unittest

from scripts.actions_approval import stop_plan
from scripts.diagnosis_summary import build_summary, test_info as make_test
from scripts.health_history import health_entry
from scripts.report_decision import prepare_delivery, result_delivery
from scripts.report_html_report import render_html_report
from scripts.report_markdown_report import render_markdown_report
from scripts.report_support_bundle import share_summaries
from scripts.update_check import review_delivery
from test_diagnosis_summary import case


def diagnosis(day, *, branch="crash_in_play", lang="zh-CN", version=None):
    report = case(day, scenario="home")
    report.update(mode="M2_READ_ONLY", lang=lang, test_info=make_test(scenario="home", game_version=version))
    report["triage"]["branch"] = branch
    return report


class RecurrenceDeliveryTests(unittest.TestCase):
    def test_no_version_required_and_notes_do_not_change_evidence_or_leave_in_exports(self):
        prior = health_entry(diagnosis(21))
        for lang, label in (("zh-CN", "近 30 天记录到 2 次闪退"), ("en", "2 crashes recorded in 30 days")):
            current = diagnosis(22, lang=lang)
            original = deepcopy(current)
            result = review_delivery(current, [prior])
            note, = result["recurrence"]
            self.assertEqual((note["type"], note["count"], note["scenario"]), ("crash", 2, "home"))
            self.assertEqual(current, original)
            self.assertEqual({k: v for k, v in result.items() if k != "recurrence"}, original)
            self.assertEqual(build_summary(result), build_summary(original))
            self.assertEqual(health_entry(result), health_entry(original))
            self.assertTrue(share_summaries(result, lang))
            self.assertEqual(share_summaries(result, lang), share_summaries(original, lang))
            page = render_html_report(result)
            self.assertIn('href="#recurrence"', page.split('id="agent-plan"')[0])
            self.assertEqual(page.count('id="recurrence"'), 1)
            self.assertIn(label, page.split('id="professional"')[1])
            self.assertIn(label, render_markdown_report(result))

    def test_previous_note_is_dropped_when_rebuilding_or_closing_a_plan(self):
        report = diagnosis(22)
        old = dict(report, recurrence=[{"type": "stale"}])
        prior = [health_entry(diagnosis(21))]
        self.assertNotIn("recurrence", review_delivery(old, []))
        self.assertNotIn("recurrence", prepare_delivery(old))
        fresh = review_delivery(old, prior)
        self.assertEqual(fresh["recurrence"][0]["type"], "crash")
        self.assertEqual(old["recurrence"][0]["type"], "stale")
        plan = fresh["repair_plan"]
        stopped = stop_plan(plan, current_plan_id=plan["plan_id"])
        closed = result_delivery(fresh, stopped)
        self.assertNotIn("recurrence", closed)
        self.assertNotIn("recurrence", review_delivery(closed, prior))

    def test_only_latest_distinct_incident_of_the_same_kind_is_shown(self):
        for branch in ("performance", "login_fail", "high_latency", "disconnect"):
            with self.subTest(branch=branch):
                old = [health_entry(diagnosis(20)), health_entry(diagnosis(21))]
                current = diagnosis(23, branch=branch)
                self.assertNotIn("recurrence", review_delivery(current, old))
                prior = health_entry(diagnosis(22, branch=branch))
                note, = review_delivery(current, [*old, prior, prior])["recurrence"]
                self.assertEqual((note["type"], note["count"]), (branch, 2))
                seen = [prior, health_entry(current)]
                self.assertNotIn("recurrence", review_delivery(current, seen))
                self.assertNotIn("recurrence", review_delivery(diagnosis(20, branch=branch), seen))

    def test_ineligible_deliveries_are_silent_even_with_an_old_note(self):
        prior = [health_entry(diagnosis(21))]
        base = diagnosis(22)
        analysis = base["analysis"]
        variants = [dict(mode=mode) for mode in ("quality", "feedback", "update_check", "windows_repair")]
        variants.extend(dict(analysis=dict(analysis, scope={flag: True}))
                        for flag in ("system_stop", "fatal_hardware_error", "historical"))
        variants.extend((dict(redaction={"applied": False}), dict(analysis=dict(analysis, incident_choices=[])),
                         dict(analysis=dict(analysis, incident_at=None)), dict(analysis=dict(analysis, status="historical")),
                         dict(test_info=make_test(test_at="2026-12-22T15:00:00Z", outcome="recurred")),
                         dict(comparison={"summary": "retest"}), dict(test_info={"partial": True})))
        for variant in variants:
            with self.subTest(variant=variant):
                source = dict(base, recurrence=[{"type": "stale"}], **variant)
                self.assertNotIn("recurrence", review_delivery(source, prior))
        for branch in ("loading_stall", "app_hang", "update_fail"):
            rows = [health_entry(diagnosis(21, branch=branch))]
            self.assertNotIn("recurrence", review_delivery(diagnosis(22, branch=branch), rows))

    def test_version_review_and_recurrence_can_coexist_without_cross_contamination(self):
        prior = [health_entry(diagnosis(21, version="2.9"))]
        current = diagnosis(22, version="3.0")
        result = review_delivery(current, prior)
        self.assertEqual(result["checkup"]["trigger"], "version_change")
        self.assertEqual(result["recurrence"][0]["count"], 2)
        self.assertNotIn("recurrence", result["checkup"])
        self.assertNotIn("recurrence", health_entry(result))

    def test_missing_report_clock_never_reuses_an_earlier_note_or_breaks_delivery(self):
        prior = [health_entry(diagnosis(21, version="3.0"))]
        for stamp in (None, "invalid", "0001-01-03T12:00:00Z"):
            report = dict(diagnosis(22), generated_at_utc=stamp)
            self.assertEqual(review_delivery(dict(report, recurrence=[{"type": "stale"}]), prior), report)
