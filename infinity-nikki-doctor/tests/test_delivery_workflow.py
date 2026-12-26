"""Offline contract between CLI evidence, the host's review, consent and report export."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent / "tools"))

from render_samples import diagnose
from scripts import actions_approval as gate, run_diagnosis as diag
from scripts.report_decision import prepare_delivery, result_delivery
from scripts.report_html_report import render_html_report
from scripts.report_markdown_report import render_markdown_report
from scripts.report_redact import Redactor
from scripts.report_writer import export_delivery
from scripts.validate import ValidationError


class DeliveryWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.oom = diagnose("P3")
        cls.gpu = diagnose("P1")

    def test_invalid_incident_rejected_before_probes(self):
        for invalid in ("", "2026-12-24", "2026-12-24T12:07:12", "2026-11-31T12:07:12Z"):
            out, err = StringIO(), StringIO()
            with self.subTest(invalid=invalid), patch.object(diag, "collect_raw_cim") as collect:
                with redirect_stdout(out), redirect_stderr(err):
                    self.assertEqual(2, diag.main(["--incident-at", invalid]))
                collect.assert_not_called()
                self.assertEqual("", out.getvalue())
                self.assertIn("--incident-at", err.getvalue())

    def test_explicit_incident_survives_agent_review(self):
        report = diagnose("P1", extra_args=["--incident-at", "2026-12-21T20:31:04+08:00"])
        for data in (report, prepare_delivery(report)):
            self.assertEqual("2026-12-21T12:31:04+00:00", data["input"]["incident_at"])
            self.assertEqual(data["input"]["incident_at"], data["analysis"]["incident_at"])
            self.assertIn("2026-12-21 12:31:04 UTC", str(data["analysis"]["basis"]))

    def test_emit_actions_is_not_required_for_proposals(self):
        self.assertFalse(self.gpu.get("actions"))
        plan = self.gpu["repair_plan"]
        self.assertEqual("pending", plan["status"])
        self.assertTrue(plan["agent"] and plan["manual"])
        html = render_html_report(self.gpu)
        for doc in (html, render_markdown_report(self.gpu)):
            titles = ["分析结论", "AI 可以帮你做的", "需要你操作的"]
            offsets = [doc.index(t) for t in titles]
            self.assertEqual(sorted(offsets), offsets)
            self.assertIn(plan["approval_prompt"], doc)
            self.assertIn(self.gpu["analysis"]["cause"], doc)
        self.assertIn("复制全部指令", html)
        for item in plan["agent"]:
            self.assertIn("复制“执行 " + item["code"] + "”", html)
        manual = html.split('id="manual-plan"', 1)[1].split("</section>", 1)[0]
        self.assertNotIn("copy-phrase", manual)
        self.assertNotIn(plan["approval_prompt"], manual)

    def test_ticket_and_plan_use_the_same_incident(self):
        for data in (self.oom, prepare_delivery(self.oom)):
            self.assertEqual("out_of_memory_explicit", data["analysis"]["rule_ids"][0])
            for fact in ("Out of memory", "15320", "14200"):
                self.assertIn(fact, data["analysis"]["basis"][0])
            ticket = data["support_bundle"]["ticket_body"]
            self.assertIn("Out of memory", ticket)
            self.assertNotIn("out_of_memory_explicit", ticket)
            self.assertNotIn("DXGI_ERROR_DEVICE_REMOVED", ticket)
            self.assertNotIn("dxgi_device_removed", ticket)
            self.assertIn(data["analysis"]["cause"], ticket)
            self.assertNotIn("driver_install", str(data["repair_plan"]))
            self.assertIn("15320", str(data["repair_plan"]))
            self.assertIn("14200", str(data["repair_plan"]))

    def test_review_never_inherits_scope_or_status(self):
        snapshot = deepcopy(self.oom)
        snapshot["analysis"]["cause"] = "stale"
        snapshot["repair_plan"].update(status="completed", agent=[{"id": "untrusted"}])
        with self.assertRaises(ValueError):
            prepare_delivery(snapshot, review={"cause": "unsupported"})
        with self.assertRaises(ValueError):
            prepare_delivery(snapshot, review={"basis": ["data"], "rule_ids": ["custom"]})
        with self.assertRaises(ValueError):
            prepare_delivery(dict(snapshot, redaction={"applied": False}))
        first, second = (prepare_delivery(snapshot) for _ in range(2))
        plan = first["repair_plan"]
        self.assertNotIn("stale", str(first["analysis"]))
        self.assertNotIn("untrusted", str(plan))
        self.assertEqual("pending", plan["status"])
        with self.assertRaises(gate.ApprovalError):
            gate.approve_plan(plan, plan["approval_prompt"], current_plan_id=second["repair_plan"]["plan_id"])
        reviewed = prepare_delivery(snapshot, capabilities={}, review={
            "basis": ["用户对照了报错时间。"], "cause": "分配失败 <script>bad()</script> 令牌CLEAN-0123456789ABCDEF",
        })
        html = render_html_report(reviewed)
        self.assertIn("用户对照了报错时间", html)
        self.assertNotIn("CLEAN-0123456789ABCDEF", html)
        self.assertNotIn("<script>bad()", html)
        self.assertNotIn('class="copy-phrase"', html)

    def test_partial_approval_separate_result_no_tokens_no_replay(self):
        report = prepare_delivery(self.oom)
        original = deepcopy(report)
        plan = report["repair_plan"]
        pin = dict(current_plan_id=plan["plan_id"])
        live = gate.approve_plan(plan, plan["approval_example"], **pin)
        live = gate.start_next(live, **pin)
        with self.assertRaises(ValueError):
            result_delivery(report, live)
        message = r"本次模拟，余量 3.4 GB。令牌RESTORE-0123456789ABCDEF，D:\Private\backup。"
        done = gate.record_result(live, "A1", "succeeded", message, **pin)
        tampered = deepcopy(done)
        tampered["agent"][1].update(status="succeeded", result="unsanctioned")
        with self.assertRaises(ValueError):
            result_delivery(report, tampered)
        changed = deepcopy(report)
        changed["repair_plan"]["agent"][0]["title"] = "Different action"
        with self.assertRaises(ValueError):
            result_delivery(changed, done)
        old = dict(report, follow_up={"summary": "prior retest", "next_step": "old advice"})
        self.assertNotIn("follow_up", result_delivery(old, done))
        result = result_delivery(report, done, follow_up={"summary": "采样结束。", "next_step": "请复测。"})
        self.assertEqual(original, report)
        self.assertEqual(["succeeded", "skipped"], [i["status"] for i in result["repair_plan"]["agent"]])
        self.assertEqual(plan["manual"], result["repair_plan"]["manual"])
        self.assertNotIn("state_id", result["repair_plan"])
        with tempfile.TemporaryDirectory() as folder:
            path = export_delivery(report, Path(folder) / "plan.html")
            before = path.read_bytes()
            with self.assertRaises(ValidationError):
                export_delivery(result, path)
            after = export_delivery(result, Path(folder) / "result.html").read_text("utf-8")
            self.assertEqual(before, path.read_bytes())
            for value in ("本次结果", "操作成功 1", "已跳过 1", "3.4 GB"):
                self.assertIn(value, after)
            for value in ("RESTORE-0123", "Private", "unsanctioned", 'class="copy-phrase"', plan["approval_prompt"]):
                self.assertNotIn(value, after)

    def test_clock_survives_redaction_alongside_ip_addresses(self):
        text = Redactor().redact("12:07:12 UTC 2001:db8::ff00:42:8329 192.168.1.2")
        self.assertEqual("12:07:12 UTC <IP> <IP>", text)


if __name__ == "__main__":
    unittest.main()
