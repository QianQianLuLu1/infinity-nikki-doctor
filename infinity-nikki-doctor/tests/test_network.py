"""Player-facing networking decisions with no real DNS lookups or network connections."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest
from unittest.mock import patch

from scripts import actions_approval as gate, report_decision as delivery
from scripts.triage_questionnaire import decide_branch
from test_v07_delivery import run_cli


class NetworkTests(unittest.TestCase):
    def test_outcome_over_stage_and_negation(self):
        for hint, expected in (
            ("登录时提示网络连接超时", "login_fail"), ("登不上去，提示登录失败", "login_fail"),
            ("传送后频繁掉线，回到登录界面", "disconnect"), ("不是闪退，是掉线", "disconnect"),
            ("Disconnected from server", "disconnect"), ("Login failed", "login_fail"),
            ("游戏一直60帧，延迟300ms", "high_latency"), ("帧率稳定，ping 很高", "high_latency"),
            ("掉线后游戏闪退", "crash_in_play"), ("登录界面读条不动", "loading_stall"),
            ("没掉线，只掉帧", "performance"), ("下载卡住", "update_fail"),
            ("not disconnected, low fps", "performance"), ("传送时延迟很高，随后退回桌面", "crash_scene"),
        ):
            with self.subTest(hint=hint):
                self.assertEqual(decide_branch(None, hint)[0], expected)

    def test_offline_only_matches_nearby_events(self):
        data = {"ok": True, "events": [], "network": [
            {"kind": "wifi", "at": "2026-12-24T12:02:01Z", "ssid": "secret-ssid"},
            {"kind": "dns_cn", "at": "2026-12-24T12:03:00Z"},
            {"kind": "dns_global", "at": "2026-12-24T12:03:00Z"},
            {"kind": "wifi", "at": "2026-12-21T12:02:01Z"}]}
        rc, raw = run_cli("--symptom", "disconnect", "--region", "cn", "--incident-at",
                          "2026-12-24T20:03:00+08:00", "--emit-actions", collect_crash_events=data)
        self.assertEqual(rc, 0)
        self.assertNotIn("secret-ssid", raw)
        rep = json.loads(raw)
        self.assertEqual(rep["network"]["near"], {"wifi": 1, "dns_cn": 1})
        self.assertEqual(rep["analysis"]["scope"]["network"], "disconnect")
        self.assertFalse(rep["repair_plan"]["agent"])
        self.assertFalse(rep["actions"]["items"])
        self.assertIn("掉线", rep["support_bundle"]["ticket_title"])
        self.assertFalse(json.loads(run_cli("--symptom", "disconnect", collect_crash_events=data)[1])["network"]["near"])
        self.assertEqual(run_cli("--region", "unknown")[0], 2)

    def test_only_exact_independent_authorization_dispatches(self):
        rep = json.loads(run_cli("--symptom", "high_latency", "--region", "global")[1])
        report = delivery.prepare_delivery(rep, capabilities={"network_check": True})
        plan = report["repair_plan"]
        self.assertEqual([a["id"] for a in plan["agent"]], ["network_check"])
        args = {"current_plan_id": plan["plan_id"]}
        with patch("scripts.collect_win_cim.check_official_connection") as probe:
            with self.assertRaises(gate.ApprovalError):
                gate.approve_plan(plan, "执行全部 A 项", **args)
            with self.assertRaises(gate.ApprovalError):
                delivery.network_delivery(report, plan, **args)
            live = gate.start_next(gate.approve_plan(plan, "执行 A1", **args), **args)
            changed = dict(report, network=dict(rep["network"], region="cn"))
            with self.assertRaises(gate.ApprovalError):
                delivery.network_delivery(changed, live, **args)
            probe.assert_not_called()
            probe.return_value = {"region": "global", "dns": "ok", "tcp": "ok", "elapsed_ms": 59,
                                  "private": "secret-ip"}
            done = delivery.network_delivery(report, live, **args)
            with self.assertRaises(gate.ApprovalError):
                delivery.network_delivery(report, live, **args)
            probe.assert_called_once_with("global")
            self.assertNotIn("secret-ip", str(done))
            self.assertEqual(done["network"]["check"]["tcp"], "ok")
            self.assertIn("官网", done["analysis"]["basis"][-1])
            self.assertIn("游戏内延迟", str(done["analysis"]["limitations"]))
            self.assertEqual(done["repair_plan"]["agent"][0]["status"], "succeeded")

    def test_website_failure_is_not_reported_as_a_success_or_retried(self):
        base = json.loads(run_cli("--symptom", "disconnect", "--region", "cn")[1])
        for dns, tcp in (("ok", "timeout"), ("ok", "failed"), ("blocked", "skipped"), ("failed", "skipped")):
            report = delivery.prepare_delivery(base, capabilities={"network_check": True})
            plan = report["repair_plan"]
            pin = {"current_plan_id": plan["plan_id"]}
            running = gate.start_next(gate.approve_plan(plan, "执行 A1", **pin), **pin)
            outcome = {"region": "cn", "dns": dns, "tcp": tcp}
            with patch("scripts.collect_win_cim.check_official_connection", return_value=outcome) as probe:
                done = delivery.network_delivery(report, running, **pin)
                self.assertEqual(done["network"]["check"]["tcp"], tcp)
                self.assertEqual(done["repair_plan"]["agent"][0]["status"], "failed")
                with self.assertRaises(gate.ApprovalError):
                    delivery.network_delivery(report, running, **pin)
                probe.assert_called_once_with("cn")

    def test_no_active_probe_if_region_unknown_or_stop(self):
        for argv in (["--symptom", "disconnect"], ["--symptom-hint", "掉线后电脑蓝屏", "--region", "cn"]):
            report = delivery.prepare_delivery(json.loads(run_cli(*argv)[1]), capabilities={"network_check": True})
            self.assertFalse(report["repair_plan"]["agent"])

    def test_only_categorical_network_answers(self):
        for answer in ("network_env=home-private", "connection_scope=email", "network_env=on,network_env=off"):
            self.assertEqual(run_cli("--symptom", "disconnect", "--answer", answer)[0], 2)

    def test_wrapper_uses_a_fixed_script_and_a_deadline(self):
        from scripts.collect_win_cim import check_official_connection
        with patch("scripts.collect_win_cim.subprocess.run") as process:
            self.assertEqual(check_official_connection("someone.example"), {})
            process.assert_not_called()
            process.return_value = subprocess.CompletedProcess([], 0, b'{"region":"cn","dns":"timeout","tcp":"skipped"}')
            self.assertEqual(check_official_connection("cn")["dns"], "timeout")
            args, options = process.call_args
            self.assertEqual(args[0][-3:], ["-Region", "cn", "-Approve"])
            self.assertEqual(Path(args[0][-4]).name, "check_network.ps1")
            self.assertFalse(options["shell"])
            self.assertEqual(options["timeout"], 12)
            process.side_effect = subprocess.TimeoutExpired([], 12)
            self.assertEqual(check_official_connection("global"), {})

    @unittest.skipUnless(shutil.which("powershell.exe"), "Windows PowerShell only")
    def test_website_addresses_offline(self):
        from scripts.collect_win_cim import get_powershell_path
        from scripts.network_advice import SITES

        script = Path(__file__).resolve().parents[1] / "scripts" / "check_network.ps1"
        cmd = [get_powershell_path(), "-NoLogo", "-NoProfile", "-NonInteractive"]
        text = script.read_text("ascii")
        self.assertEqual(set(re.findall(r"['\"]([a-z]+(?:\.[a-z]+){2,})['\"]", text)), set(SITES.values()))
        self.assertEqual(text.count("GetHostAddressesAsync("), 1)
        self.assertEqual(text.count("ConnectAsync($ip, 443)"), 1)
        self.assertNotRegex(text, r"(?i)webrequest|webclient|httpclient|invoke-expression|start-process|downloadstring")
        # Parse the whole file, but execute just the pure address predicate and the no-approval branch.
        fragment = text[text.index("function Test-WebsitePublicAddress"):text.index("$site = if")]
        self.assertNotRegex(fragment, r"(?i)connectasync|sockets|net\.dns|invoke-|start-")
        command = r"""
$ErrorActionPreference = 'Stop'
$e=$null
[void][System.Management.Automation.Language.Parser]::ParseFile((Resolve-Path 'scripts/check_network.ps1'), [ref]$null, [ref]$e)
if ($e.Count) { exit 3 }
""" + fragment + r"""
foreach ($ip in @('127.0.0.1','192.168.0.1','172.31.0.1','100.100.0.1','10.0.0.1','198.19.0.1',
                  '192.0.2.4','169.254.1.1','203.0.113.1','0.0.0.0','224.0.1.1','239.1.1.1',
                  '::1','::ffff:192.168.0.1','fc00::3','fe80::1','2002:abcd::1','2001:db8::1','3fff::1')) {
    if (Test-WebsitePublicAddress $ip) { throw $ip }
}
foreach ($ip in @('1.1.1.1','8.8.8.8','2606:4700:4700::1111')) {
    if (-not (Test-WebsitePublicAddress $ip)) { throw $ip }
}
"""
        result = subprocess.run([*cmd, "-Command", command], capture_output=True, timeout=15, cwd=script.parents[1])
        self.assertEqual(result.returncode, 0, result.stderr)
        guarded = subprocess.run([*cmd, "-File", str(script), "-Region", "cn"], capture_output=True, timeout=10)
        self.assertEqual(guarded.returncode, 2, guarded.stderr)
