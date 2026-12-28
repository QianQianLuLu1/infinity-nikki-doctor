"""No live registry, process control, network, installer or power changes."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import actions_approval as gate, repair_local as local
from scripts.diagnosis_summary import build_summary, validate_summary
from scripts.repair_session import RepairSession
from scripts.validate import ValidationError
from scripts.report_html_report import render_html_report
from scripts.report_markdown_report import render_markdown_report


def report(en=False):
    lang = "en" if en else "zh-CN"
    return {"lang": lang, "schema_version": "m2.v1", "mode": "M2_READ_ONLY",
            "generated_at_utc": "2026-12-22T01:00:00Z", "redaction": {"applied": True},
            "triage": {"branch": "performance", "scenario": "home"},
            "analysis": {"cause": "Low FPS", "direction": "Check load", "status": "observed",
                         "rule_ids": [], "scope": {"performance": True}},
            "repair_plan": gate.new_plan([], [], lang, "local")}


def apply(session, reply="执行 A1"):
    return session.execute(reply, current_plan_id=session.report["repair_plan"]["plan_id"])


class LocalTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        for ctx in (patch.dict(os.environ, LOCALAPPDATA=str(self.root)),
                    patch.object(local, "_closed"), patch.object(local, "_invoke", side_effect=AssertionError("no real calls"))):
            ctx.start()
            self.addCleanup(ctx.stop)
        self.path = self.root/"X6Game/Saved/Config/Windows/GameUserSettings.ini"
        self.path.parent.mkdir(parents=True)
        self.original = b"[ScalabilityGroups]\nsg.TextureQuality=2\nNotForReport=RawData"
        self.path.write_bytes(self.original)

    def config(self):
        return RepairSession(report(), "graphics_reset", facts={"reset_requested": True}, target=self.path)

    def test_approvals_scoped_to_live_card(self):
        session = self.config()
        preview = session.report
        plan = preview["repair_plan"]
        self.assertEqual(plan["schema_version"], "repair_plan.v3")
        self.assertEqual(plan["approval_prompt"], "执行 A1")
        for reply in ("执行全部 A 项", "马上执行 A1", "执行 A1、A2", "不用执行 A1", "", True, "执行 A1、A1"):
            with self.assertRaises(gate.ApprovalError):
                apply(session, reply)
        with self.assertRaises(gate.ApprovalError):
            session.execute("执行 A1", current_plan_id=self.config().report["repair_plan"]["plan_id"])
        stale = dict(plan, schema_version="repair_plan.v2")
        with self.assertRaises(gate.ApprovalError):
            gate.approve_plan(stale, "执行 A1", current_plan_id=plan["plan_id"])
        fake = gate.new_plan([{"id": "graphics_reset"}], [], "zh-CN", "backup")
        with self.assertRaises(gate.ApprovalError):
            gate.approve_plan(fake, "执行 A1", current_plan_id=fake["plan_id"])
        self.assertFalse((self.root/"NikkiDoctor").exists())
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_config_round_trip_keeps_regenerated_file_and_privacy(self):
        session = self.config()
        self.assertFalse((self.root/"NikkiDoctor").exists())
        res = apply(session)
        self.assertEqual(res["repair_outcome"]["state"], "verified")
        self.assertFalse(self.path.exists())
        self.assertEqual(build_summary(res)["test"]["changes"], ["graphics_reset"])
        with self.assertRaises(gate.ApprovalError):
            apply(session)
        self.path.write_bytes(b"regenerated data")
        recovery = RepairSession(res, "graphics_reset", target=self.path, recovery=session.recovery_key)
        restored = apply(recovery)
        self.assertEqual(restored["repair_outcome"]["state"], "restored")
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual([p.read_bytes() for p in self.path.parent.glob("*.bak")], [b"regenerated data"])
        for data in (session.report, res, restored):
            for text in (render_html_report(data), render_markdown_report(data), json.dumps(data, ensure_ascii=False)):
                self.assertNotIn(session.recovery_key, text)
                self.assertNotIn(str(self.root), text)
                self.assertNotIn("RawData", text)
        self.assertNotIn('class="copy-phrase"', render_html_report(restored))

    def test_file_state_drift_stops_without_move(self):
        session = self.config()
        self.path.write_bytes(b"[ScalabilityGroups]\nsg.TextureQuality=1")
        result = apply(session)
        self.assertEqual(result["repair_outcome"]["state"], "blocked")
        self.assertEqual(build_summary(result)["repair"]["state"], "blocked")
        self.assertTrue(self.path.is_file())
        self.assertFalse((self.root/"NikkiDoctor").exists())
        with self.assertRaises(gate.ApprovalError):
            apply(session)

    def test_only_plain_game_settings_and_real_files(self):
        for data in (b"", b"_XYP_opaque\nsg.TextureQuality=3", b"random-settings"):
            self.path.write_bytes(data)
            with self.assertRaises(gate.ApprovalError):
                self.config()
        self.path.write_bytes(self.original)
        for name in ("Engine.ini", "PSOVersion.ini", "Other/GameUserSettings.ini", "PaperBin"):
            with self.assertRaises(gate.ApprovalError):
                RepairSession(report(), "graphics_reset", target=self.path.parent/name, facts={"reset_requested": True})
        os.link(self.path, self.root/"link.ini")
        with self.assertRaises(gate.ApprovalError):
            self.config()

    def test_private_regenerated_file_and_stale_plans_do_not_authorize_a_change(self):
        for overrides in (dict(schema_version="repair_plan.v2"), dict(status="stopped")):
            source = report()
            source["repair_plan"].update(overrides)
            with self.assertRaises(gate.ApprovalError):
                RepairSession(source, "graphics_reset", target=self.path, facts={"reset_requested":True})
        s = self.config()
        apply(s)
        private = b"_XYP_private_setting"
        self.path.write_bytes(private)
        with self.assertRaises(gate.ApprovalError):
            RepairSession.requested("graphics_reset", target=self.path, recovery=s.recovery_key)
        self.assertEqual(self.path.read_bytes(), private)
        self.assertEqual(local._sidecar(self.path,s.recovery_key).read_bytes(), self.original)

    def test_receipt_and_backup_mismatch(self):
        session = self.config()
        apply(session)
        for key in ("../private", "0"*31, "123"):
            with self.assertRaises(gate.ApprovalError):
                RepairSession(report(), "graphics_reset", target=self.path, recovery=key)
        local._sidecar(self.path, session.recovery_key).write_bytes(b"sg.TextureQuality=1")
        with self.assertRaises(gate.ApprovalError):
            RepairSession(report(), "graphics_reset", target=self.path, recovery=session.recovery_key)

    def test_power_plan_timer_restores_and_respects_manual_change(self):
        for interrupt, manual in ((False, False), (True, False), (False, True)):
            system = {"active": local.SAVER, "plans": [local.SAVER, local.BALANCED, local.PERFORMANCE], "ac": True}
            def invoke(action, target, commit=None):
                if commit is None:
                    return dict(system)
                self.assertEqual(commit["before"], system["active"])
                system["active"] = commit["after"]
                return {"state": "verified"}
            def wait(n):
                self.assertEqual(n, 60)
                self.assertEqual(system["active"], local.BALANCED)
                if interrupt:
                    raise KeyboardInterrupt()
                if manual:
                    system["active"] = local.PERFORMANCE
            with patch.object(local, "_invoke", side_effect=invoke), patch.object(local.time, "sleep", side_effect=wait):
                s = RepairSession(report(), "power_plan", facts={"on_ac": True}, minutes=1)
                result = apply(s)
                self.assertEqual(system["active"], local.PERFORMANCE if manual else local.SAVER)
                self.assertEqual(result["repair_outcome"]["state"], "unverified" if interrupt or manual else "restored")

    def test_gpu_preference_preserves_other_properties_and_exact_executable(self):
        exe = self.root/"X6Game/Binaries/Win64/X6Game-Win64-Shipping.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"synthetic game")
        data = report()
        data["gpu"] = {"has_integrated_gpu": True, "has_discrete_gpu": True}
        with self.assertRaises(gate.ApprovalError):
            RepairSession(data, "gpu_preference", target=exe)
        data["analysis"]["scope"]["game_gpu_kind"] = "integrated"
        for original in (None, "Other=1;GpuPreference=1;Keep=0;", "Keep=1;"):
            state = {"value": original}
            def invoke(action, target, commit=None):
                if not commit:
                    return dict(state)
                state["value"] = commit["after"]
                return {"state": "verified"}
            with patch.object(local, "_invoke", side_effect=invoke):
                s = RepairSession(data, "gpu_preference", target=exe)
                self.assertEqual(apply(s)["repair_outcome"]["state"], "verified")
                self.assertIn("GpuPreference=2", state["value"])
                if original:
                    self.assertIn("Keep=", state["value"])
                undo = RepairSession(data, "gpu_preference", recovery=s.recovery_key, target=exe)
                self.assertEqual(apply(undo)["repair_outcome"]["state"], "restored")
                self.assertEqual(state["value"], original)
        for bad in ("GpuPreference=1;GpuPreference=0;", "GpuPreference=4;"):
            with self.assertRaises(gate.ApprovalError):
                local._gpu_value(bad)

    def test_paging_requires_pressure_and_checks_restoration(self):
        data = report()
        data["system_policy"] = {"findings": [{"code": "pagefile_disabled"}]}
        with self.assertRaises(gate.ApprovalError):
            RepairSession(data, "pagefile_auto", facts={"space_checked": True})
        data["analysis"]["rule_ids"] = ["out_of_memory_explicit"]
        snapshot = {"paging": {"auto": False, "entries": []}, "admin": True}
        def invoke(action, target, commit=None):
            if not commit:
                return deepcopy(snapshot)
            snapshot["paging"]["auto"] = commit["after"]
            return {"state": "reboot_pending"}
        with patch.object(local, "_invoke", side_effect=invoke):
            s = RepairSession(data, "pagefile_auto", facts={"space_checked": True})
            result = apply(s)
            self.assertEqual(result["repair_outcome"]["state"], "reboot_pending")
            self.assertEqual(build_summary(result)["test"]["changes"], [])
            self.assertEqual(build_summary(result)["repair"]["state"], "reboot_pending")
            for text in (render_html_report(result), render_markdown_report(result)):
                self.assertIn("待重启核验", text)
                self.assertNotIn("操作成功", text)
            snapshot["paging"]["entries"] = [{"drive": "C", "min": 0, "max": 0}]
            with self.assertRaises(gate.ApprovalError):
                RepairSession(data, "pagefile_auto", recovery=s.recovery_key)
            snapshot["paging"]["entries"] = []
            restore = RepairSession(data, "pagefile_auto", recovery=s.recovery_key)
            self.assertEqual(apply(restore)["repair_outcome"]["state"], "reboot_pending")
            self.assertFalse(snapshot["paging"]["auto"])

    def test_os_repairs_require_admin_evidence_and_separate_consent(self):
        for key in ("dism_repair", "sfc_repair"):
            facts = {"backup_ready": True, "corruption_confirmed": True, "store_ready": True}
            with self.assertRaises(gate.ApprovalError):
                RepairSession(report(), key)
            with patch.object(local, "_invoke", return_value={"admin": False}), self.assertRaises(gate.ApprovalError):
                RepairSession(report(), key, facts=facts)
            with patch.object(local, "_invoke", side_effect=[{"admin": True}, {"admin": True}, {"state": "unverified"}]) as inv:
                session = RepairSession(report(True), key, facts=facts)
                with self.assertRaises(gate.ApprovalError):
                    apply(session, "Run all AI actions")
                result = apply(session, "Run A1")
                self.assertEqual(result["repair_plan"]["status"], "stopped")
                self.assertEqual(len(inv.call_args_list), 3)
                self.assertNotIn("verified", build_summary(result)["test"]["changes"])

    def test_non_windows_and_unsupported_diagnoses_never_start_repairs(self):
        for flag in ("system_stop", "fatal_hardware_error"):
            data = report()
            data["analysis"]["scope"][flag] = True
            with self.assertRaises(gate.ApprovalError):
                RepairSession(data, "graphics_reset", target=self.path, facts={"reset_requested": True})
        with self.assertRaises(gate.ApprovalError):
            RepairSession(report(), "arbitrary_command")

    def test_interactive_approval_and_observed_results(self):
        data = report()
        data["runtime_libs"] = {"vc_runtime": {"x64": {"status": "not_installed", "installed": False}}}
        data["observations"] = {"software": {"obs": "confirmed"}}
        for action, facts, proof in (
                ("verify_client", {"verify_requested": True, "space_checked": True, "channel": "steam"}, {"integrity_ok": True}),
                ("vc_setup", {"arch": "x64", "module_matched": True}, {"official_source": True, "publisher_verified": True,
                            "exit_code": 0, "version_checked": True}),
                ("quit_app", {"app": "obs", "saved": True}, {"exited_normally": True})):
            for done in (True, False):
                session = RepairSession(data, action, facts=facts)
                plan_id = session.report["repair_plan"]["plan_id"]
                with self.assertRaises(gate.ApprovalError):
                    apply(session)
                receipt = session.begin_assisted("执行 A1", current_plan_id=plan_id)
                self.assertEqual(receipt["action"], action)
                result = session.finish_assisted(current_plan_id=plan_id, observed=dict(proof, target_checked=done))
                self.assertEqual(result["repair_outcome"]["state"], "verified" if done else "unverified")
                with self.assertRaises(gate.ApprovalError):
                    session.finish_assisted(current_plan_id=plan_id, observed=proof)

    def test_driver_package_target_matches_current_adapter_and_different_release(self):
        data = report()
        data["repair_plan"] = gate.new_plan([], [{"id":"driver_install"}], "zh-CN", "test")
        data["gpu"] = {"adapters":[{"gpu_kind":"discrete", "vendor":"nvidia",
                                   "name":"GeForce RTX 5070", "driver_version":"32.0.15.7602"}]}
        facts = {"compatible":True, "rollback_ready":True, "version":"576.28"}
        for options in (dict(facts, version="576.02"), dict(facts, version="32.0.15.7602"),
                        dict(facts, version="vc_setup"), dict(facts, rollback_ready=False)):
            with self.assertRaises(gate.ApprovalError):
                RepairSession(data, "gpu_setup", facts=options)
        session = RepairSession(data, "gpu_setup", facts=facts)
        pid = session.report["repair_plan"]["plan_id"]
        exe = self.root/"simulated.exe"
        exe.write_bytes(b"never run")
        with self.assertRaises(gate.ApprovalError):
            session.check_installer(exe, current_plan_id=pid)
        item = session.begin_assisted("执行 A1", current_plan_id=pid)
        self.assertIn("RTX 5070",item["target"])
        self.assertIn("576.28",item["target"])
        check = dict(publisher="nvidia", valid=True, sha256="F"*64)
        with patch.object(local, "_invoke", return_value=check) as check_call:
            self.assertEqual(session.check_installer(exe, current_plan_id=pid),check)
            check_call.assert_called_once_with("installer_check", {"path":str(exe), "publisher":"nvidia"})
        for invalid in (dict(check, publisher="intel"), dict(check, valid=False), dict(check, sha256="invalid")):
            with patch.object(local, "_invoke", return_value=invalid), self.assertRaises(gate.ApprovalError):
                session.check_installer(exe, current_plan_id=pid)
        result = session.finish_assisted(current_plan_id=pid, observed={"target_checked":True, "publisher_verified":True,
                     "official_source":True, "exit_code":3010, "version_checked":True})
        self.assertEqual(result["repair_outcome"]["state"],"reboot_pending")
        self.assertNotIn("simulated.exe",str(result))
        self.assertEqual(build_summary(result)["test"]["changes"], [])
        data["analysis"]["scope"]["driver_changed_since_log"] = True
        with self.assertRaises(gate.ApprovalError):
            RepairSession(data, "gpu_setup", facts=facts)

    def test_live_decline_consumes_session_without_side_effects(self):
        from scripts.repair_session import interactive
        import io
        session = self.config()
        card = session.report["repair_plan"]["agent"][0]
        self.assertNotEqual(card["why"], card["target_summary"])
        with patch("sys.stdin.isatty", return_value=True), patch("builtins.input", return_value="暂不执行"), \
                patch("sys.stdout", new_callable=io.StringIO) as output:
            self.assertIsNone(interactive(session))
        self.assertIn("已取消", output.getvalue())
        with self.assertRaises(gate.ApprovalError):
            apply(session)
        self.assertTrue(self.path.is_file())
        self.assertFalse((self.root/"NikkiDoctor").exists())

    def test_terminal_bridge_does_not_authorize_piped_input(self):
        from scripts.repair_session import interactive
        import io
        session = self.config()
        with patch("sys.stdin",io.StringIO("执行 A1\n")), self.assertRaises(gate.ApprovalError):
            interactive(session)
        self.assertTrue(self.path.is_file())
        with patch("sys.stdin.isatty", return_value=True), patch("builtins.input", return_value="执行 A1"), \
                patch("sys.stdout", new_callable=io.StringIO) as output, patch("sys.stderr", new_callable=io.StringIO) as private:
            result = interactive(session)
        self.assertEqual(result["repair_outcome"]["state"],"verified")
        self.assertIn(session.recovery_key,private.getvalue())
        self.assertNotIn(session.recovery_key,output.getvalue())
        self.assertEqual(json.loads(output.getvalue().splitlines()[0])["purpose"],"windows_repair")

    def test_encoded_and_protected_paths_are_excluded(self):
        for raw in ("_XYP_foo\nsg.TextureQuality=2".encode("utf-16"),
                    b"\xef\xbb\xbf_XYP_foo\nsg.TextureQuality=2"):
            self.path.write_bytes(raw)
            with self.assertRaises(gate.ApprovalError):
                self.config()
        self.path.write_bytes(self.original)
        with patch.dict(os.environ, SystemRoot=str(self.root)), self.assertRaises(gate.ApprovalError):
            self.config()
        with self.assertRaises(gate.ApprovalError):
            local._plain(self.root/"PaperBin"/"x")

    def test_standalone_player_request_is_not_a_diagnosis(self):
        for action in ("gpu_setup", "vc_setup", "power_plan", "graphics_reset", "verify_client"):
            with self.assertRaises(gate.ApprovalError):
                RepairSession.requested(action)
        session = RepairSession.requested("graphics_reset", facts={"reset_requested":True}, target=self.path)
        self.assertIn("未进行故障诊断", render_html_report(session.report))
        result = apply(session)
        self.assertIn("已备份", render_markdown_report(result))
        with self.assertRaises(ValidationError):
            build_summary(result)
        restored = RepairSession.requested("graphics_reset", target=self.path, recovery=session.recovery_key)
        self.assertEqual(apply(restored)["repair_outcome"]["state"],"restored")
        self.assertEqual(self.path.read_bytes(), self.original)
        verify = RepairSession.requested("verify_client", facts={"space_checked":True,
                                       "verify_requested":True, "channel":"steam"})
        self.assertIn("Steam", render_html_report(verify.report))

    def test_v2_read_repair_fields_whitelisted(self):
        data = build_summary(report())
        data.pop("repair")
        data["schema_version"] = "diagnosis_summary.v2"
        upgraded = validate_summary(data)
        self.assertEqual(upgraded["repair"], {})
        with self.assertRaises(ValidationError):
            validate_summary(dict(upgraded, repair={"action": "quit_app", "state": "verified", "undo": False, "path": "raw"}))


@unittest.skipUnless(os.name == "nt", "Windows PowerShell parser")
class CompanionTests(unittest.TestCase):
    def test_parse_and_simulate_helper_without_windows_changes(self):
        path = Path(local.__file__).with_name("repair_windows.ps1")
        source = path.read_text("ascii")
        for forbidden in ("-ExecutionPolicy", "Invoke-Expression", "Restart-Computer", "Stop-Process", "Start-Process",
                          "Remove-Item", "set-itemproperty", "reg.exe", "cmd.exe", "Invoke-WebRequest"):
            self.assertNotIn(forbidden.lower(), source.lower())
        script = ("$e=$null;$t=$null; $null=[System.Management.Automation.Language.Parser]::ParseFile('"
                  + str(path).replace("'", "''") + "',[ref]$t,[ref]$e); if ($e.Count) { throw $e[0] }")
        subprocess.run([local.get_powershell_path(), "-NoProfile", "-NonInteractive", "-Command", script],
                       check=True, capture_output=True, timeout=15)
        # Exercise the guard before native commands can be reached.
        run = subprocess.run([local.get_powershell_path(), "-NoProfile", "-NonInteractive", "-File", str(path), "-Mode", "Commit"],
                             input=b'{"action":"invalid"}', capture_output=True, timeout=15)
        self.assertNotEqual(run.returncode, 0)
        self.assertNotIn(str(path).encode(), run.stdout)
