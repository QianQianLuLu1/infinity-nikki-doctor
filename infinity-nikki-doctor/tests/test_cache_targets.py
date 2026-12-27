"""Temporary cache trees only. No real device or game lookups."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import clean_cache, clean_safety, validate, actions_approval as gate
from scripts.report_decision import cache_delivery


class TargetTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.local = self.base / "Local"
        self.backup = self.base / "Backup"
        self.backup.mkdir()
        for rel in ("NVIDIA/DXCache", "NVIDIA/VkCache", "NVIDIA/GLCache", "D3DSCache"):
            path = self.local / rel
            path.mkdir(parents=True)
            (path / "x.bin").write_bytes(b"Original")
        self.targets = "DirectX:D3DSCache,NVIDIA:DXCache"

    def run_cache(self, *args, process_results=None):
        stream = io.StringIO()
        with (patch.dict(os.environ, LOCALAPPDATA=str(self.local)),
              patch.object(clean_cache, "collect_raw_cim", return_value={"ok": True, "blocks": {"processes": []}},
                           side_effect=process_results),
              patch.object(clean_cache, "discover_game_path", return_value={}),
              contextlib.redirect_stdout(stream), contextlib.redirect_stderr(io.StringIO())):
            status = clean_cache.main([*args, "--format", "json"])
        return status, json.loads(stream.getvalue() or "{}")

    def test_all_cache_roots_are_excluded_from_backup_and_reports(self):
        for relative in clean_safety.CLEAN_WHITELIST:
            cache = self.local / relative
            cache.mkdir(parents=True, exist_ok=True)
            with self.subTest(root=relative):
                with self.assertRaises(validate.ValidationError):
                    validate.validate_backup_base_path(str(cache), local_appdata=self.local)
                with self.assertRaises(validate.ValidationError):
                    validate.validate_output_target(str(cache / "diagnosis.html"), fmt="html", local_appdata=self.local)

    def test_shared_inputs_are_rejected_before_file_lookups(self):
        for check in (validate.validate_game_path, validate.validate_log_path, validate.validate_official_snapshot_path,
                      validate.validate_output_target, validate.validate_backup_base_path, validate.validate_manifest_file_path,
                      clean_safety._validate_local_appdata):
            with (self.subTest(check=check), patch.object(Path, "resolve", side_effect=AssertionError),
                  patch.object(Path, "stat", side_effect=AssertionError), patch.object(Path, "lstat", side_effect=AssertionError)):
                with self.assertRaises(validate.ValidationError):
                    check(r"\\invalid.example\share\file.md")

    def test_bound_targets_verify_and_tamper(self):
        code, preview = self.run_cache("plan", "--targets", self.targets)
        self.assertEqual(code, 0)
        self.assertEqual(preview["total_files"], 2)
        args = ["--backup-dir", str(self.backup), "--confirm-token", preview["confirm_token"]]
        self.assertEqual(self.run_cache("apply", "--groups", "DirectX,NVIDIA", *args)[0], 2)
        self.assertFalse(list(self.backup.iterdir()))
        code, result = self.run_cache("apply", "--targets", self.targets, *args)
        self.assertEqual(code, 0, result)
        self.assertFalse((self.local / "NVIDIA/DXCache/x.bin").exists())
        self.assertTrue((self.local / "NVIDIA/GLCache/x.bin").exists())
        self.assertTrue((self.local / "NVIDIA/VkCache/x.bin").exists())
        manifest, = self.backup.glob("*/manifest.json")
        verify = ["verify", "--manifest", str(manifest)]
        with patch.object(clean_safety, "compute_restore_token", side_effect=AssertionError):
            status, info = self.run_cache(*verify)
        self.assertEqual(status, 0)
        self.assertEqual(info["would_restore"], 2)
        self.assertFalse(info["write_performed"])
        self.assertNotIn("restore_token", info)
        self.assertNotIn("x.bin", str(info))
        (self.local / "D3DSCache/x.bin").write_bytes(b"New")
        self.assertEqual(self.run_cache(*verify)[1]["conflict_count"], 1)
        (manifest.parent / "NVIDIA/DXCache/x.bin").write_bytes(b"Corrupted")
        code, bad = self.run_cache(*verify)
        self.assertEqual((code, bad["unavailable_count"]), (4, 1))
        self.assertEqual((self.local / "D3DSCache/x.bin").read_bytes(), b"New")
        self.assertFalse((self.local / "NVIDIA/DXCache/x.bin").exists())

    def test_same_total_renamed_file_invalidates_preview(self):
        result = self.run_cache("plan", "--targets", self.targets)[1]
        path = self.local / "D3DSCache/x.bin"
        path.rename(path.with_name("y.bin"))
        status, _ = self.run_cache("apply", "--targets", self.targets, "--backup-dir", str(self.backup),
                                   "--confirm-token", result["confirm_token"])
        self.assertEqual(status, 2)
        self.assertTrue(path.with_name("y.bin").exists())
        self.assertFalse(list(self.backup.iterdir()))

    def test_scope_and_host_checks(self):
        for options in (["--targets", "../unknown"], ["--targets", ""],
                        ["--groups", "NVIDIA", "--targets", self.targets]):
            self.assertEqual(self.run_cache("plan", *options)[0], 2)
        plan = cache_delivery("a fresh round", targets=self.targets)["repair_plan"]
        pin = dict(current_plan_id=plan["plan_id"])
        approved = gate.start_next(gate.approve_plan(plan, "执行 A1", **pin), **pin)
        full = self.run_cache("plan", "--groups", "DirectX,NVIDIA")[1]
        with self.assertRaises(gate.ApprovalError):
            gate.record_preview(approved, "A1", full, **pin, local_target=str(self.backup))
        selected = self.run_cache("plan", "--targets", self.targets)[1]
        ready = gate.record_preview(approved, "A1", selected, **pin, local_target=str(self.backup))
        self.assertEqual(ready["agent"][0]["status"], "waiting_confirmation")
        self.assertNotIn("VkCache", str(ready))

    def _backup_one(self):
        _, plan = self.run_cache("plan", "--targets", "DirectX:D3DSCache")
        code, _ = self.run_cache("apply", "--targets", "DirectX:D3DSCache",
                                 "--backup-dir", str(self.backup), "--confirm-token", plan["confirm_token"])
        self.assertEqual(code, 0)
        return next(self.backup.glob("*/manifest.json"))

    def test_missing_cache_root_is_recreated_only_after_restore_confirmation(self):
        manifest = self._backup_one()
        root = self.local / "D3DSCache"
        root.rmdir()
        for mode in ("verify", "rollback"):
            status, info = self.run_cache(mode, "--manifest", str(manifest))
            self.assertEqual(status, 0)
            self.assertEqual(info["would_restore"], 1)
            self.assertFalse(root.exists())
        status, restored = self.run_cache("rollback", "--manifest", str(manifest),
                                          "--confirm-token", info["restore_token"])
        self.assertEqual(status, 0)
        self.assertEqual(restored["restored_count"], 1)
        self.assertEqual((root / "x.bin").read_bytes(), b"Original")

    def test_backup_manifest_must_fit_the_read_limit_before_any_deletion(self):
        preview = self.run_cache("plan", "--targets", self.targets)[1]
        with patch.object(validate, "MANIFEST_MAX_BYTES", 64):
            status, result = self.run_cache("apply", "--targets", self.targets, "--backup-dir", str(self.backup),
                                            "--confirm-token", preview["confirm_token"])
        self.assertEqual(status, 4)
        self.assertEqual(result["status"], "backup_failed")
        self.assertFalse(list(self.backup.glob("*/manifest.json")))
        self.assertEqual((self.local / "D3DSCache/x.bin").read_bytes(), b"Original")

    def test_process_restart_or_lost_visibility_after_backup_stops_deletion(self):
        preview = self.run_cache("plan", "--targets", self.targets)[1]
        initial = {"ok": True, "blocks": {"processes": [{"ProcessName": "Explorer"}]}}
        for later in ({"ok": True, "blocks": {"processes": [{"ProcessName": "InfinityNikkiLauncher"}]}},
                      {"ok": False, "blocks": {}}, {"ok": True, "blocks": {"processes": None}}):
            with self.subTest(later=later), patch.object(clean_cache.cleaner, "execute_clean_after_backup") as cleaner:
                status, result = self.run_cache("apply", "--targets", self.targets, "--backup-dir", str(self.backup),
                                                "--confirm-token", preview["confirm_token"], process_results=[initial, later])
                cleaner.assert_not_called()
                self.assertEqual((status, result.get("status")), (4, "process_recheck_failed"))
                self.assertTrue(result["manifest_created"])
                self.assertEqual(result["freed_bytes"], 0)
                self.assertEqual((self.local / "D3DSCache/x.bin").read_bytes(), b"Original")
                self.assertEqual((self.local / "NVIDIA/DXCache/x.bin").read_bytes(), b"Original")

    def test_damage_between_backup_and_deletion_preserves_all_sources(self):
        save = clean_cache.backup.create_verified_backup
        preview = self.run_cache("plan", "--targets", self.targets)[1]
        for name in ("manifest.json", "NVIDIA/DXCache/x.bin"):
            def corrupt(*args, **kwargs):
                result = save(*args, **kwargs)
                self.assertTrue(result["ok"])
                (Path(result["backup_root"]) / name).write_bytes(b"Damaged!")
                return result
            with (self.subTest(name=name), patch.object(clean_cache.backup, "create_verified_backup", corrupt),
                  patch.object(clean_cache.cleaner, "execute_clean_after_backup") as cleaner):
                status, result = self.run_cache("apply", "--targets", self.targets, "--backup-dir", str(self.backup),
                                                "--confirm-token", preview["confirm_token"])
                cleaner.assert_not_called()
                self.assertEqual((status, result.get("status")), (4, "backup_failed"))
                self.assertEqual((self.local / "D3DSCache/x.bin").read_bytes(), b"Original")
                self.assertEqual((self.local / "NVIDIA/DXCache/x.bin").read_bytes(), b"Original")

    def test_restore_exclusive_creation_keeps_a_concurrent_new_file(self):
        manifest = self._backup_one()
        _, preview = self.run_cache("rollback", "--manifest", str(manifest))
        dst = self.local / "D3DSCache/x.bin"
        normal_open = open

        def race(path, mode, *args, **kwargs):
            if Path(path) == dst and mode in ("xb", "wb"):
                dst.write_bytes(b"New file")
            return normal_open(path, mode, *args, **kwargs)

        with patch("builtins.open", side_effect=race):
            status, result = self.run_cache("rollback", "--manifest", str(manifest),
                                            "--confirm-token", preview["restore_token"])
        self.assertEqual(status, 0)
        self.assertEqual(dst.read_bytes(), b"New file")
        self.assertEqual(result["conflict_count"], 1)
        self.assertEqual(result["restored_count"], 0)

    def test_untrusted_manifest_is_rejected_before_restoration(self):
        manifest = self._backup_one()
        raw = manifest.read_text("utf-8")
        bad = json.loads(raw)
        bad["targets"][0]["files"][0]["relpath"] = "dir./a.bin"
        for text in (raw.replace("{", '{"status":"invalid",', 1), json.dumps(bad),
                     json.dumps(dict(json.loads(raw), total_bytes=7654)),
                     json.dumps(dict(json.loads(raw), groups=["NVIDIA"])),
                     json.dumps(dict(json.loads(raw), targets=[]))):
            with self.subTest(value=text[:48]):
                manifest.write_text(text, encoding="utf-8")
                self.assertEqual(self.run_cache("verify", "--manifest", str(manifest))[0], 2)
                self.assertFalse((self.local / "D3DSCache/x.bin").exists())

    def test_hard_linked_files_are_excluded_from_the_cache_list(self):
        twin = self.base / "other.bin"
        try:
            os.link(self.local / "D3DSCache/x.bin", twin)
        except OSError:
            self.skipTest("Host does not support hard links here")
        status, plan = self.run_cache("plan", "--targets", "DirectX:D3DSCache")
        self.assertEqual(status, 0)
        self.assertEqual(plan["total_files"], 0)
        self.assertEqual(twin.read_bytes(), b"Original")

    def test_unknown_process_query_is_not_a_clean_bill_of_health(self):
        for value in (None, "failure", [None], [{"MissingName": 1}]):
            self.assertIsNone(clean_safety.check_game_not_running({"processes": value})["is_running"])

    def test_evidence_selects_the_same_scope_in_both_plans(self):
        from scripts.actions_catalog import build_actions
        from scripts.actions_plan import build_repair_plan
        from test_actions_approval import _case
        for api, wanted in (("D3D12", ["DirectX:D3DSCache", "NVIDIA:DXCache"]),
                            ("Vulkan", ["NVIDIA:VkCache"]), ("OpenGL", ["NVIDIA:GLCache"]),
                            ("Unknown Vulkan or OpenGL", [])):
            data = _case("shader_compile_failure")
            data["analysis"]["scope"]["render_api"] = api
            plan = build_repair_plan(data)
            selected = [row for row in plan["agent"] if row["id"] == "cache_clean"]
            actions = [row for row in build_actions(data)["items"] if row["id"] == "cache_clean"]
            self.assertEqual([row["targets"] for row in selected], [wanted] if wanted else [])
            self.assertEqual([row["dry_run"][-2:] for row in actions], [["--targets", ",".join(wanted)]] if wanted else [])
        data["analysis"] = {"scope": {"historical": True}, "rule_ids": ["shader_compile_failure"]}
        self.assertNotIn("cache_clean", str(build_actions(data)["items"]))

    def test_standalone_host_verification_never_opens_a_restore_step(self):
        from scripts.report_decision import result_delivery
        from scripts.report_html_report import render_html_report
        from scripts.report_markdown_report import render_markdown_report
        manifest = self._backup_one()
        for bad in ({"groups": ["DirectX"]}, {"restore": True}, {"targets": self.targets}):
            with self.assertRaises(ValueError):
                cache_delivery("only-verify", verify=True, **bad)
        for lang, reply in (("zh-CN", "执行 A1"), ("en", "Run A1")):
            rep = cache_delivery("only-verify", verify=True, lang=lang)
            plan = rep["repair_plan"]
            self.assertFalse(plan["manual"])
            opts = {"current_plan_id": plan["plan_id"]}
            live = gate.start_next(gate.approve_plan(plan, reply, **opts), **opts)
            self.assertEqual(live["agent"][0]["operation"], "cache_verify")
            _, output = self.run_cache("verify", "--manifest", str(manifest))
            for change in ({"restore_token":"forbidden"}, {"total_files":23}, {"write_performed":True}):
                with self.assertRaises(gate.ApprovalError):
                    gate.record_cache_result(live, "A1", dict(output, **change), **opts)
            with self.assertRaises(gate.ApprovalError):
                gate.record_result(live, "A1", "succeeded", "ok", **opts)
            final = gate.record_cache_result(live, "A1", output, **opts)
            self.assertEqual(final["status"], "completed")
            done = result_delivery(rep, final)
            for text in (render_html_report(done), render_markdown_report(done)):
                self.assertIn("SHA-256", text)
                self.assertNotIn("RESTORE-", text)
                self.assertNotIn("确认恢复缓存", text)
                self.assertNotIn(str(manifest), text)
        self.assertFalse((self.local / "D3DSCache/x.bin").exists())
