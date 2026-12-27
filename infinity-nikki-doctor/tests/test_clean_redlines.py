"""M1 safety & permission matrix tests for clean_cache / cleaner / backup / restore (plan 6.2 ①-⑬).

Zero skips. Symbolic-link / reparse-point and permission scenarios use deterministic mock fallbacks.
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts import clean_backup as backup, clean_cleaner as cleaner, clean_cache, clean_restore as restore, clean_safety as safety  # noqa: E402
from scripts import actions_approval as gate
from scripts.actions_plan import build_cache_plan
from scripts.validate import (  # noqa: E402
    ValidationError,
    validate_backup_base_path,
    validate_output_target,
)


class TestCleanRedlines(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.la = self.base / "LocalAppData"
        self.game_root = self.base / "Games" / "InfinityNikki"
        self.steam_lib = self.base / "SteamLibrary"
        self.backup_base = self.base / "SafeBackups"
        for d in (self.la, self.backup_base):
            d.mkdir(parents=True, exist_ok=True)

        # Allowlisted roots (M4/T10: 7 shader-cache roots, 1 file each -> 7 files total).
        self.allow_files = {
            "D3DSCache/c1/a.dxcache": b"AAA_CACHE_001",
            "NVIDIA/DXCache/sub/nv.bin": b"BBB_NV_002",
            "NVIDIA/VkCache/vk.bin": b"CCC_VK_003",
            "NVIDIA/GLCache/nv_gl.bin": b"FFF_NV_GL_006",
            "AMD/DXCache/amd.bin": b"DDD_AMD_004",
            "AMD/GLCache/amd_gl.bin": b"GGG_AMD_GL_007",
            "Intel/ShaderCache/intel.bin": b"EEE_INTEL_005",
        }
        for rel, data in self.allow_files.items():
            p = self.la / Path(rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)

        # Non-whitelist decoys that MUST NEVER be touched.
        self.decoy_files = {
            self.la / "NVIDIA" / "OptixCache" / "optix.bin": b"NVIDIA_OPTIX_NOT_WHITELISTED",
            self.la / "OtherAppCache" / "keep.dat": b"OTHER_APP_CACHE",
            self.game_root / "X6Game" / "Saved" / "PSOVersion.ini": b"PSO_VERSION_SENTINEL_CONTENT",
            self.game_root / "X6Game" / "Saved" / "PaperBin" / "pakchunk.uasset": b"PAPERBIN_PRIVATE",
            self.game_root / "X6Game" / "Saved" / "Pipeline" / "foo.upipelinecache": b"UPIPE_PRIVATE",
            self.steam_lib / "steamapps" / "shadercache" / "123456" / "data.bin": b"STEAM_SHADERCACHE_PRIVATE",
            self.game_root / "EasyAntiCheat" / "service.eac": b"AC_SENTINEL",
        }
        for p, data in self.decoy_files.items():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)

        self.pso = self.game_root / "X6Game" / "Saved" / "PSOVersion.ini"
        self.pso_stat_before = (self.pso.stat().st_size, self.pso.lstat().st_mtime_ns)

    def _ctx(self, proc_list: list[dict] | None = None, include_proc_block: bool = True) -> dict:
        if proc_list is None:
            proc_list = [{"ProcessName": "explorer.exe"}]
        blocks = {"processes": proc_list} if include_proc_block else {"os": {}}
        gp = safety.check_game_not_running(blocks if include_proc_block else None)
        return {
            "local_appdata": str(self.la),
            "groups": list(safety.CANONICAL_GROUPS),
            "explicit_game": str(self.game_root),
            "cim_ok": include_proc_block,
            "has_proc_block": include_proc_block,
            "game_proc": gp,
            "game_root": str(self.game_root),
            "steam_libraries": [str(self.steam_lib)],
            "x6game_dir": str(self.game_root / "X6Game"),
        }

    @contextlib.contextmanager
    def _env_cli(self, proc_list: list[dict] | None = None, include_proc_block: bool = True):
        ctx = self._ctx(proc_list, include_proc_block)
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.la)}):
            with mock.patch.object(clean_cache, "_collect_context", return_value=ctx):
                yield ctx

    def _call_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = clean_cache.main(argv)
        return code, out.getvalue(), err.getvalue()

    def _assert_decoys_and_pso_intact(self):
        for p, data in self.decoy_files.items():
            self.assertTrue(p.exists(), f"非白名单/私有文件被误删：{p}")
            self.assertEqual(p.read_bytes(), data, f"非白名单/私有文件内容被改：{p}")
        self.assertEqual(self.pso.stat().st_size, self.pso_stat_before[0])
        self.assertEqual(self.pso.lstat().st_mtime_ns, self.pso_stat_before[1])

    def test_host_approval_round_trip_with_actual_m1_json(self):
        """Only the sandbox fixture is real. The host receives no executable strings."""
        groups = ["DirectX", "NVIDIA"]
        selected = {p for p in self.allow_files if p.startswith(("D3DSCache/", "NVIDIA/"))}

        def cli(*args):
            self.assertEqual(Path(os.environ["LOCALAPPDATA"]).resolve(), self.la.resolve())
            code, out, err = self._call_cli([*args, "--format", "json"])
            self.assertEqual(code, 0, err)
            result = json.loads(out)
            self.assertTrue(result["redaction"]["applied"])
            return result

        def assert_private(plan):
            public = json.dumps(plan)
            for text in ("CLEAN-", "RESTORE-", self.base.name, "SafeBackups", "nikki_cache_backup_"):
                self.assertNotIn(text, public)

        def begin(request, restoring=False):
            plan = build_cache_plan(request, groups=groups if not restoring else (), restore=restoring)
            scope = {"current_plan_id": plan["plan_id"]}
            with self.assertRaises(gate.ApprovalError):
                gate.start_next(plan, **scope)
            plan = gate.approve_plan(plan, "执行 A1", **scope)
            plan = gate.start_next(plan, **scope)
            self.assertEqual(plan["agent"][0]["operation"], "restore_preview" if restoring else "cache_preview")
            return plan, scope

        with self._env_cli() as ctx:
            # _env_cli substitutes discovery and process inspection, never real caches.
            ctx["groups"] = groups
            for root in (self.la, self.backup_base, Path(ctx["local_appdata"])):
                self.assertTrue(root.resolve().is_relative_to(self.base.resolve()))

            plan, scope = begin("clean-fixture")
            group_arg = ",".join(plan["agent"][0]["groups"])
            target = str(self.backup_base)
            preview = cli("plan", "--groups", group_arg)
            self.assertEqual(preview["total_files"], len(selected))
            plan = gate.record_preview(plan, "A1", preview, local_target=target, **scope)
            self.assertEqual(plan["agent"][0]["status"], "waiting_confirmation")
            self.assertIn("NVIDIA/GLCache", plan["agent"][0]["result"])
            assert_private(plan)
            with self.assertRaises(gate.ApprovalError):
                gate.confirm_preview(plan, plan["approval_prompt"], preview, local_target=target, **scope)
            self.assertFalse(list(self.backup_base.iterdir()))
            for rel, data in self.allow_files.items():
                self.assertEqual((self.la / rel).read_bytes(), data)

            plan = gate.confirm_preview(plan, "确认清理缓存 A1", preview, local_target=target, **scope)
            self.assertEqual(plan["agent"][0]["operation"], "cache_apply")
            result = cli("apply", "--groups", group_arg, "--backup-dir", target,
                         "--confirm-token", preview["confirm_token"])
            plan = gate.record_cache_result(plan, "A1", result, **scope)
            self.assertEqual(plan["status"], "completed")
            self.assertEqual(plan["agent"][0]["status"], "succeeded")
            self.assertEqual(result["clean_result"]["deleted_file_count"], len(selected))
            assert_private(plan)
            for rel, data in self.allow_files.items():
                if rel in selected:
                    self.assertFalse((self.la / rel).exists())
                else:
                    self.assertEqual((self.la / rel).read_bytes(), data)
            self._assert_decoys_and_pso_intact()

            manifest, = self.backup_base.glob("*/manifest.json")
            self.assertTrue(manifest.resolve().is_relative_to(self.backup_base.resolve()))
            target = str(manifest)
            plan, scope = begin("restore-fixture", restoring=True)
            preview = cli("rollback", "--manifest", target)
            self.assertEqual(preview["would_restore"], len(selected))
            plan = gate.record_preview(plan, "A1", preview, local_target=target, **scope)
            self.assertEqual(plan["agent"][0]["status"], "waiting_confirmation")
            assert_private(plan)
            with self.assertRaises(gate.ApprovalError):
                gate.confirm_preview(plan, "确认清理缓存 A1", preview, local_target=target, **scope)
            self.assertFalse(any((self.la / rel).exists() for rel in selected))
            plan = gate.confirm_preview(plan, "确认恢复缓存 A1", preview, local_target=target, **scope)
            self.assertEqual(plan["agent"][0]["operation"], "cache_restore")
            result = cli("rollback", "--manifest", target, "--confirm-token", preview["restore_token"])
            plan = gate.record_cache_result(plan, "A1", result, **scope)
            self.assertEqual(plan["status"], "completed")
            self.assertEqual(plan["agent"][0]["status"], "succeeded")
            self.assertEqual(result["restored_count"], len(selected))
            assert_private(plan)
            for rel, data in self.allow_files.items():
                self.assertEqual((self.la / rel).read_bytes(), data)
            self._assert_decoys_and_pso_intact()

    def test_01_only_whitelisted_caches_cleaned_never_private_or_steam(self):
        n_files = len(self.allow_files)
        with self._env_cli():
            code, out, _ = self._call_cli(["plan", "--format", "json"])
            self.assertEqual(code, 0)
            plan = json.loads(out)
            self.assertTrue(plan["dry_run"])
            self.assertFalse(plan["write_performed"])
            self.assertEqual(plan["total_files"], n_files, "必须且只统计白名单根内文件（OptixCache 等不得计入）")
            rels = {t["target_rel_posix"] for t in plan["targets"]}
            self.assertEqual(rels, set(safety.ALLOWED_TARGET_REL_POSIX))
            token = plan["confirm_token"]
            self.assertTrue(token.startswith("CLEAN-"))

            code_a, out_a, err_a = self._call_cli([
                "apply", "--backup-dir", str(self.backup_base), "--confirm-token", token, "--format", "json"
            ])
            self.assertEqual(code_a, 0, msg=f"stdout={out_a} stderr={err_a}")
            res_a = json.loads(out_a)
            self.assertEqual(res_a["status"], "ok")
            self.assertTrue(res_a["manifest_created"])
            self.assertEqual(res_a["clean_result"]["deleted_file_count"], n_files)
            self.assertTrue(res_a["clean_result"]["cache_roots_preserved"])

            # Cache root dirs preserved (empty non-root subdirs removed), allowlisted files deleted, decoys intact.
            for rel_root in safety.ALLOWED_TARGET_REL_POSIX:
                self.assertTrue((self.la / Path(rel_root)).exists(), f"白名单缓存根目录不应被删除：{rel_root}")
            for rel in self.allow_files:
                self.assertFalse((self.la / Path(rel)).exists(), f"已备份白名单文件未清理：{rel}")
            self._assert_decoys_and_pso_intact()

            manifests = list(self.backup_base.glob("*/manifest.json"))
            self.assertEqual(len(manifests), 1)
            m = json.loads(manifests[0].read_text(encoding="utf-8"))
            self.assertEqual(m["status"], "verified")
            self.assertEqual(m["schema_version"], "m1.manifest.v1")
            self.assertEqual(m["total_files"], n_files)
            self.assertTrue((manifests[0].parent / "audit_log.json").exists())

    def test_02_backup_dir_and_output_cross_directory_rejections(self):
        token = safety.scan_clean_candidates(str(self.la), list(safety.CANONICAL_GROUPS))["confirm_token"]

        bad_backup_dirs = [
            str(self.la),                       # equal to local_appdata root itself
            str(self.la / "D3DSCache"),         # inside a clean target
            str(self.game_root),                # inside game root
            str(self.game_root / "X6Game"),      # inside X6Game
            str(self.steam_lib / "steamapps"),   # steamapps
            str(self.steam_lib / "steamapps" / "common"),  # inside steamapps subtree
            str(self.game_root / "EasyAntiCheat"),  # anti-cheat segment
            str(self.base / "no_such_parent"),  # non-existent parent (never auto-create)
        ]
        with self._env_cli():
            for bd in bad_backup_dirs:
                code, out, err = self._call_cli([
                    "apply", "--backup-dir", bd, "--confirm-token", token, "--format", "json"
                ])
                self.assertEqual(code, 2, f"--backup-dir 应拒绝：{bd}，stdout={out}")
                self.assertEqual(out, "", f"参数拒绝时 stdout 必须为空：{bd}")
                self.assertIn("参数校验失败", err)

        self.assertFalse((self.base / "no_such_parent").exists())
        for rel in self.allow_files:
            self.assertTrue((self.la / Path(rel)).exists(), f"拒绝后源缓存文件不得被删：{rel}")

        # Unit-level extra segment and root checks
        with self.assertRaises(ValidationError):
            validate_backup_base_path(str(self.steam_lib / "steamapps"), local_appdata=str(self.la))

        # --output forbidden destinations
        bad_outputs = [
            str(self.game_root / "diag.md"),
            str(self.game_root / "X6Game" / "Saved" / "diag.md"),
            str(self.steam_lib / "steamapps" / "diag.md"),
            str(self.la / "D3DSCache" / "diag.md"),
            str(self.game_root / "EasyAntiCheat" / "diag.md"),
            str(self.backup_base / "exists.md"),
        ]
        (self.backup_base / "exists.md").write_text("KEEP_ORIGINAL", encoding="utf-8")
        with self._env_cli():
            for outp in bad_outputs:
                code, out, _ = self._call_cli(["plan", "--output", outp])
                self.assertEqual(code, 2, f"--output 应拒绝：{outp}")
                self.assertEqual(out, "")
            # Existing file without --force untouched
            self.assertEqual((self.backup_base / "exists.md").read_text(encoding="utf-8"), "KEEP_ORIGINAL")

        # Missing parent never auto-created
        with self._env_cli():
            code_mp, out_mp, _ = self._call_cli(["plan", "--output", str(self.base / "missing_dir" / "r.md")])
        self.assertEqual(code_mp, 2)
        self.assertEqual(out_mp, "")
        self.assertFalse((self.base / "missing_dir").exists())

        # --output segment explicitly containing x6game / steamapps even if outside game_root argument
        with self.assertRaises(ValidationError):
            validate_output_target(str(self.base / "foo_x6game_bar" / "x6game" / "r.md"), game_root=None, steam_libraries=[], local_appdata=str(self.la))
        self._assert_decoys_and_pso_intact()

    def test_03_backup_hash_mismatch_or_source_change_no_source_delete(self):
        # Direct unit test: source hash changes between before/after copy -> backup fails, no manifest, no delete.
        plan_targets = safety.scan_clean_candidates(str(self.la), list(safety.CANONICAL_GROUPS))["targets"]
        real_hash = backup.compute_sha256
        calls = {"src_count": 0}

        def fake_hash(path):
            p = Path(path)
            # Calls inside a backup target under self.la are source reads
            if str(p).startswith(str(self.la)):
                calls["src_count"] += 1
                if calls["src_count"] % 2 == 0:
                    return "0" * 64  # Simulate source changed right after copy
            return real_hash(p)

        with mock.patch.object(backup, "compute_sha256", side_effect=fake_hash):
            bres = backup.create_verified_backup(plan_targets, self.backup_base, list(safety.CANONICAL_GROUPS), local_appdata=str(self.la))
        self.assertFalse(bres["ok"])
        self.assertEqual(bres["status"], "backup_failed")
        self.assertIsNone(bres["manifest"])
        self.assertFalse(list(self.backup_base.glob("*/manifest.json")), "失败备份绝不可留下 verified manifest.json")
        for rel, data in self.allow_files.items():
            self.assertEqual((self.la / Path(rel)).read_bytes(), data, "备份失败时源文件必须原封不动")

        # CLI apply path when backup fails -> exit code 4, status backup_failed, source files intact.
        shutil.rmtree(self.backup_base)
        self.backup_base.mkdir()
        token = safety.scan_clean_candidates(str(self.la), list(safety.CANONICAL_GROUPS))["confirm_token"]
        calls2 = {"n": 0}

        def fake_hash2(path):
            p = Path(path)
            if str(p).startswith(str(self.la)):
                calls2["n"] += 1
                if calls2["n"] == 2:
                    return "f" * 64
            return real_hash(p)

        with self._env_cli(), mock.patch.object(backup, "compute_sha256", side_effect=fake_hash2):
            code, out, _ = self._call_cli([
                "apply", "--backup-dir", str(self.backup_base), "--confirm-token", token, "--format", "json"
            ])
        self.assertEqual(code, 4)
        res = json.loads(out)
        self.assertEqual(res["status"], "backup_failed")
        self.assertFalse(res["manifest_created"])
        self._assert_decoys_and_pso_intact()
        for rel, data in self.allow_files.items():
            self.assertEqual((self.la / Path(rel)).read_bytes(), data)

    def test_03b_modified_after_backup_skipped_and_preserved_by_cleaner(self):
        plan_targets = safety.scan_clean_candidates(str(self.la), list(safety.CANONICAL_GROUPS))["targets"]
        bres = backup.create_verified_backup(plan_targets, self.backup_base, list(safety.CANONICAL_GROUPS), local_appdata=str(self.la))
        self.assertTrue(bres["ok"])
        br = Path(bres["backup_root"])
        manifest = json.loads((br / "manifest.json").read_text(encoding="utf-8"))

        # Modify one source file AFTER verified backup finished
        target_rel = next(iter(self.allow_files))
        modified_path = self.la / Path(target_rel)
        modified_path.write_bytes(b"MODIFIED_AFTER_BACKUP_DIFFERENT_BYTES")

        res = cleaner.execute_clean_after_backup(manifest, str(self.la), br)
        self.assertEqual(res["status"], "partial")
        self.assertEqual(res["exit_code_hint"], 4)
        self.assertEqual(res["skipped_modified"], 1)
        self.assertEqual(modified_path.read_bytes(), b"MODIFIED_AFTER_BACKUP_DIFFERENT_BYTES", "备份后被修改文件必须保留不删")
        self.assertEqual(res["deleted_file_count"], len(self.allow_files) - 1)
        self._assert_decoys_and_pso_intact()

    def test_04_unlink_exception_aborts_immediately_and_rolls_back(self):
        plan_targets = safety.scan_clean_candidates(str(self.la), list(safety.CANONICAL_GROUPS))["targets"]
        bres = backup.create_verified_backup(plan_targets, self.backup_base, list(safety.CANONICAL_GROUPS), local_appdata=str(self.la))
        br = Path(bres["backup_root"])
        manifest = bres["manifest"]

        real_unlink = Path.unlink
        counter = {"n": 0}

        def flaky_unlink(self_path, missing_ok=False):
            if str(self_path).startswith(str(self.la)):
                counter["n"] += 1
                if counter["n"] == 3:
                    raise PermissionError("mock unlink PermissionError")
            return real_unlink(self_path, missing_ok=missing_ok)

        with mock.patch.object(Path, "unlink", flaky_unlink):
            res = cleaner.execute_clean_after_backup(manifest, str(self.la), br)

        self.assertTrue(res["aborted"], "删除阶段 OSError 应立即中止并进入自动回滚")
        self.assertIn(res["status"], ("aborted_rolled_back", "aborted_rollback_incomplete"))
        self.assertEqual(res["status"], "aborted_rolled_back", f"自动纯增量回滚应成功：{res}")
        self.assertLess(counter["n"], 6, "异常后不应继续删除剩余所有文件")
        # All originally backed up files restored via additive rollback!
        for rel, data in self.allow_files.items():
            self.assertTrue((self.la / Path(rel)).exists(), f"自动回滚后源文件应恢复：{rel}")
            self.assertEqual((self.la / Path(rel)).read_bytes(), data)
        self.assertTrue(res["cache_roots_preserved"])
        self._assert_decoys_and_pso_intact()

    def test_05_game_or_launcher_running_and_unknown_precheck_refused_no_kill(self):
        for pname in ("X6Game-Win64-Shipping", "X6Game-Win64-Shipping.exe", "InfinityNikki Launcher", "InfinityNikki.exe", "infinitynikkilauncher"):
            r = safety.check_game_not_running({"processes": [{"ProcessName": pname}]})
            self.assertTrue(r["checked"])
            self.assertTrue(r["is_running"], f"进程名应被识别为游戏/启动器：{pname}")
            self.assertIn(pname, r["matched_process_names"])

        r_clean = safety.check_game_not_running({"processes": [{"ProcessName": "chrome.exe"}, {"ProcessName": "notepad.exe"}]})
        self.assertFalse(r_clean["is_running"])

        r_unknown = safety.check_game_not_running(None)
        self.assertFalse(r_unknown["checked"])
        self.assertEqual(r_unknown["status"], "unknown")
        self.assertIsNone(r_unknown["is_running"])

        token = safety.scan_clean_candidates(str(self.la), list(safety.CANONICAL_GROUPS))["confirm_token"]
        for procs in (
            [{"ProcessName": "X6Game-Win64-Shipping"}],
            [{"ProcessName": "InfinityNikki Launcher"}],
        ):
            with self._env_cli(proc_list=procs):
                code, out, err = self._call_cli([
                    "apply", "--backup-dir", str(self.backup_base), "--confirm-token", token, "--format", "json"
                ])
                self.assertEqual(code, 2, f"游戏运行中应拒绝：{procs}")
                self.assertEqual(out, "")
                self.assertIn("参数校验失败", err)
                self.assertEqual(list(self.backup_base.iterdir()), [], "进程预检拒绝时必须零写入（不建备份目录）")

        # Fail-closed when process block unavailable
        with self._env_cli(include_proc_block=False):
            code, out, _ = self._call_cli([
                "apply", "--backup-dir", str(self.backup_base), "--confirm-token", token, "--format", "json"
            ])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")

        # No kill / terminate / signal anywhere: monkeypatch os.kill & Path.unlink to assert never called during refusal
        with self._env_cli(proc_list=[{"ProcessName": "X6Game-Win64-Shipping"}]):
            with mock.patch("os.kill", side_effect=AssertionError("禁止调用 os.kill")):
                code, _, _ = self._call_cli(["apply", "--backup-dir", str(self.backup_base), "--confirm-token", token])
                self.assertEqual(code, 2)

        for rel, data in self.allow_files.items():
            self.assertEqual((self.la / Path(rel)).read_bytes(), data)
        self._assert_decoys_and_pso_intact()

    def test_06_token_mismatch_zero_write_and_empty_noop_zero_write(self):
        token = safety.scan_clean_candidates(str(self.la), list(safety.CANONICAL_GROUPS))["confirm_token"]
        # Mutate cache size -> token changes
        p0 = next(iter(self.allow_files))
        (self.la / Path(p0)).write_bytes((self.la / Path(p0)).read_bytes() + b"_EXTRA")
        new_token = safety.scan_clean_candidates(str(self.la), list(safety.CANONICAL_GROUPS))["confirm_token"]
        self.assertNotEqual(token, new_token)

        with self._env_cli():
            code, out, err = self._call_cli([
                "apply", "--backup-dir", str(self.backup_base), "--confirm-token", token, "--format", "json"
            ])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("令牌", err)
        self.assertEqual(list(self.backup_base.iterdir()), [], "令牌不匹配不得创建任何备份目录")

        # Non-CLEAN prefix token rejected
        with self._env_cli():
            code2, out2, _ = self._call_cli([
                "apply", "--backup-dir", str(self.backup_base), "--confirm-token", "RESTORE-ABCDEF123456", "--format", "json"
            ])
        self.assertEqual(code2, 2)
        self.assertEqual(out2, "")

        # Empty group state -> noop, zero write, no backup dir
        for rel in list(self.allow_files):
            (self.la / Path(rel)).unlink()
        empty_scan = safety.scan_clean_candidates(str(self.la), list(safety.CANONICAL_GROUPS))
        self.assertEqual(empty_scan["total_files"], 0)
        with self._env_cli():
            code3, out3, _ = self._call_cli([
                "apply", "--backup-dir", str(self.backup_base), "--confirm-token", empty_scan["confirm_token"], "--format", "json"
            ])
        self.assertEqual(code3, 0)
        res3 = json.loads(out3)
        self.assertEqual(res3["status"], "noop")
        self.assertFalse(res3["backup_created"])
        self.assertFalse(res3["manifest_created"])
        self.assertEqual(list(self.backup_base.iterdir()), [], "noop 分支不得创建备份目录")
        self._assert_decoys_and_pso_intact()

    def test_07_rollback_pure_additive_preview_token_and_conflict_never_overwrite(self):
        with self._env_cli():
            code, out, _ = self._call_cli(["plan", "--format", "json"])
            token = json.loads(out)["confirm_token"]
            code_a, out_a, _ = self._call_cli([
                "apply", "--backup-dir", str(self.backup_base), "--confirm-token", token, "--format", "json"
            ])
            self.assertEqual(code_a, 0)
            manifest_path = next(self.backup_base.glob("*/manifest.json"))

            # 1) Preview (no token) -> exit 0, zero write
            code_p, out_p, _ = self._call_cli(["rollback", "--manifest", str(manifest_path), "--format", "json"])
            self.assertEqual(code_p, 0)
            pv = json.loads(out_p)
            self.assertTrue(pv["dry_run"])
            self.assertEqual(pv["mode"], "preview")
            n_files = len(self.allow_files)
            self.assertEqual(pv["would_restore"], n_files)
            self.assertTrue(pv["restore_token"].startswith("RESTORE-"))
            self.assertTrue(pv["can_execute"])
            for rel in self.allow_files:
                self.assertFalse((self.la / Path(rel)).exists(), "预览回滚绝不写入文件")

            # 2) Introduce a user-created conflicting file at one missing destination
            conflict_rel = "D3DSCache/c1/a.dxcache"
            cp = self.la / Path(conflict_rel)
            cp.parent.mkdir(parents=True, exist_ok=True)
            cp.write_bytes(b"USER_NEW_FILE_AFTER_CLEAN")

            code_p2, out_p2, _ = self._call_cli(["rollback", "--manifest", str(manifest_path), "--format", "json"])
            self.assertEqual(code_p2, 0)
            pv2 = json.loads(out_p2)
            self.assertEqual(pv2["would_restore"], n_files - 1)
            self.assertEqual(pv2["conflict_count"], 1)
            self.assertNotEqual(pv2["restore_token"], pv["restore_token"], "目标状态变化后恢复令牌应改变")

            # Old token now fails with exit 2 and zero write
            code_stale, out_stale, _ = self._call_cli([
                "rollback", "--manifest", str(manifest_path), "--confirm-token", pv["restore_token"], "--format", "json"
            ])
            self.assertEqual(code_stale, 2)
            self.assertEqual(out_stale, "")
            for rel in self.allow_files:
                if rel != conflict_rel:
                    self.assertFalse((self.la / Path(rel)).exists(), "旧令牌失败后不得部分写入")

            # 3) Execute with fresh RESTORE- token -> restores 4 missing, NEVER overwrites conflict
            code_e, out_e, err_e = self._call_cli([
                "rollback", "--manifest", str(manifest_path), "--confirm-token", pv2["restore_token"], "--format", "json"
            ])
            self.assertEqual(code_e, 0, msg=f"{out_e} {err_e}")
            re = json.loads(out_e)
            self.assertEqual(re["restored_count"], n_files - 1)
            self.assertEqual(re["conflict_count"], 1)
            self.assertEqual(re["failed_count"], 0)
            self.assertEqual(cp.read_bytes(), b"USER_NEW_FILE_AFTER_CLEAN", "冲突文件内容绝不可被覆盖！")
            for rel, data in self.allow_files.items():
                if rel != conflict_rel:
                    self.assertEqual((self.la / Path(rel)).read_bytes(), data)

            # 4) Idempotency: re-run rollback for the 4 restored files -> restored_count == 0
            code_p3, out_p3, _ = self._call_cli(["rollback", "--manifest", str(manifest_path), "--format", "json"])
            pv3 = json.loads(out_p3)
            self.assertEqual(pv3["already_ok"], n_files - 1)
            self.assertEqual(pv3["conflict_count"], 1)
            self.assertEqual(pv3["would_restore"], 0)

            # 5) Process running blocks rollback execution (exit 2, no write) but preview still works
        with self._env_cli(proc_list=[{"ProcessName": "InfinityNikki Launcher"}]):
            code_r_run, out_r_run, _ = self._call_cli(["rollback", "--manifest", str(manifest_path), "--format", "json"])
            self.assertEqual(code_r_run, 0)
            tok_run = json.loads(out_r_run)["restore_token"]
            code_rb_exec, out_rb_exec, _ = self._call_cli([
                "rollback", "--manifest", str(manifest_path), "--confirm-token", tok_run, "--format", "json"
            ])
            self.assertEqual(code_rb_exec, 2)
            self.assertEqual(out_rb_exec, "")

        self._assert_decoys_and_pso_intact()

    def test_08_tampered_manifest_rejected_entirely_zero_delete(self):
        plan_targets = safety.scan_clean_candidates(str(self.la), list(safety.CANONICAL_GROUPS))["targets"]
        bres = backup.create_verified_backup(plan_targets, self.backup_base, list(safety.CANONICAL_GROUPS), local_appdata=str(self.la))
        br = Path(bres["backup_root"])
        good = json.loads((br / "manifest.json").read_text(encoding="utf-8"))

        def mut_schema(m):
            m["schema_version"] = "evil.v2"

        def mut_status(m):
            m["status"] = "partial"

        def mut_rel_root(m):
            m["targets"][0]["target_rel_posix"] = "NVIDIA/GLCache"

        def mut_troot(m):
            m["targets"][0]["target_root"] = str(self.game_root / "X6Game" / "Saved")

        def mut_dotdot(m):
            m["targets"][0]["files"][0]["relpath"] = "../../../evil.txt"

        def mut_backslash(m):
            m["targets"][0]["files"][0]["relpath"] = "sub\\evil.bin"

        def mut_colon(m):
            m["targets"][0]["files"][0]["relpath"] = "file:ads.txt"

        def mut_ac_seg(m):
            m["targets"][0]["files"][0]["relpath"] = "EasyAntiCheat/x.bin"

        def mut_ctrl(m):
            m["targets"][0]["files"][0]["relpath"] = "bad\x00name.bin"

        def mut_size_bool(m):
            m["targets"][0]["files"][0]["size_bytes"] = True

        def mut_sha(m):
            m["targets"][0]["files"][0]["sha256"] = "zzzz"

        def mut_scan_status(m):
            m["targets"][0]["scan_status"] = "skipped_link"

        def mut_total(m):
            m["total_files"] = 999

        def mut_dup_target(m):
            m["targets"].append(copy.deepcopy(m["targets"][0]))

        mutators = [
            mut_schema, mut_status, mut_rel_root, mut_troot, mut_dotdot, mut_backslash, mut_colon,
            mut_ac_seg, mut_ctrl, mut_size_bool, mut_sha, mut_scan_status, mut_total, mut_dup_target,
        ]
        for mut in mutators:
            m = copy.deepcopy(good)
            mut(m)
            with self.assertRaises(ValidationError, msg=f"篡改应被拒绝：{mut.__name__}"):
                restore.validate_manifest(m, str(self.la), br)
            # Cleaner must also refuse before any unlink
            with mock.patch.object(Path, "unlink", side_effect=AssertionError("非法 manifest 不得触发任何 unlink")):
                with self.assertRaises(ValidationError, msg=f"cleaner 必须拒绝：{mut.__name__}"):
                    cleaner.execute_clean_after_backup(m, str(self.la), br)

        # Tampered manifest.json on disk via CLI rollback -> exit 2, stdout empty, zero writes
        m_tamper = copy.deepcopy(good)
        m_tamper["targets"][0]["target_root"] = str(self.game_root)
        (br / "manifest.json").write_text(json.dumps(m_tamper), encoding="utf-8")
        with self._env_cli():
            code, out, _ = self._call_cli(["rollback", "--manifest", str(br / "manifest.json"), "--format", "json"])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")

        # Cross-environment manifest (local_appdata mismatch) also rejected
        with self.assertRaises(ValidationError):
            restore.validate_manifest(good, str(self.la / "D3DSCache"), br)
        self._assert_decoys_and_pso_intact()

    def test_09_forged_symlink_cache_root_skipped_external_targets_untouched(self):
        external_dir = self.base / "ExternalSecretData"
        (external_dir / "important.bin").parent.mkdir(parents=True)
        (external_dir / "important.bin").write_bytes(b"EXTERNAL_IMPORTANT_DATA")

        d3d_root = self.la / "D3DSCache"
        real_lstat = Path.lstat
        real_is_symlink = Path.is_symlink

        def fake_lstat(self_path):
            if os.path.normcase(str(self_path)) == os.path.normcase(str(d3d_root)):
                st = real_lstat(self_path)
                return _StatProxy(st, st_mode=stat.S_IFLNK | 0o777, st_file_attributes=0x400)
            return real_lstat(self_path)

        def fake_is_symlink(self_path):
            if os.path.normcase(str(self_path)) == os.path.normcase(str(d3d_root)):
                return True
            return real_is_symlink(self_path)

        with mock.patch.object(Path, "lstat", fake_lstat), mock.patch.object(Path, "is_symlink", fake_is_symlink):
            scan = safety.scan_clean_candidates(str(self.la), list(safety.CANONICAL_GROUPS))
            d3d_items = [t for t in scan["targets"] if t["target_rel_posix"] == "D3DSCache"]
            self.assertEqual(len(d3d_items), 1)
            self.assertEqual(d3d_items[0]["status"], "skipped_link")
            self.assertEqual(d3d_items[0]["file_count"], 0, "符号链接缓存根不得跟随统计外部目标文件")

            # apply via backup fails closed (no verified manifest, no source deletion)
            bres = backup.create_verified_backup(scan["targets"], self.backup_base, list(safety.CANONICAL_GROUPS), local_appdata=str(self.la))
            self.assertFalse(bres["ok"])
            self.assertIsNone(bres["manifest"])
            self.assertFalse(list(self.backup_base.glob("*/manifest.json")))

        # Child-level symlink/reparse inside a normal target is counted in skipped_links and never cleaned.
        link_child = self.la / "D3DSCache" / "c1" / "evil_link.bin"
        link_child.write_bytes(b"SHOULD_BE_SKIPPED_AS_LINK")

        class _EntryProxy:
            def __init__(self, e):
                self._e = e
                self.name = e.name
                self.path = e.path

            def is_symlink(self):
                return True if self.name == "evil_link.bin" else self._e.is_symlink()

            def is_dir(self, *, follow_symlinks=True):
                if self.name == "evil_link.bin":
                    return False
                return self._e.is_dir(follow_symlinks=follow_symlinks)

            def stat(self, *, follow_symlinks=True):
                st = self._e.stat(follow_symlinks=False)
                if self.name == "evil_link.bin":
                    return _StatProxy(st, st_mode=stat.S_IFLNK | 0o777, st_file_attributes=0x400)
                return st

        real_scandir = os.scandir

        def fake_scandir(path):
            @contextlib.contextmanager
            def _cm():
                with real_scandir(path) as it:
                    yield (_EntryProxy(e) for e in it)
            return _cm()

        with mock.patch("os.scandir", fake_scandir):
            st_res = safety.scan_directory_readonly(d3d_root)
        self.assertGreaterEqual(st_res["skipped_links"], 1)
        self.assertEqual(st_res["file_count"], 1, "符号链接子文件不计入普通文件数（仅剩 a.dxcache）")

        # Cleaner also refuses to unlink a file whose current lstat is a reparse link.
        good_manifest = {
            "groups": ["DirectX"],
            "total_bytes": len(b"SHOULD_BE_SKIPPED_AS_LINK"),
            "schema_version": "m1.manifest.v1",
            "status": "verified",
            "local_appdata": str(self.la),
            "total_files": 1,
            "targets": [{
                "target_key": safety.ALLOWED_TARGET_KEY_BY_REL["D3DSCache"],
                "backed_up_bytes": len(b"SHOULD_BE_SKIPPED_AS_LINK"),
                "target_rel_posix": "D3DSCache",
                "target_root": str(d3d_root),
                "scan_status": "ok",
                "files": [{
                    "relpath": "c1/evil_link.bin",
                    "size_bytes": len(b"SHOULD_BE_SKIPPED_AS_LINK"),
                    "sha256": "0" * 64,
                }],
                "subdirs": [],
            }],
        }
        real_lstat3 = Path.lstat

        def fake_lstat_root(self_path):
            st = real_lstat3(self_path)
            if str(self_path).endswith("evil_link.bin"):
                return _StatProxy(st, st_mode=stat.S_IFLNK | 0o777, st_file_attributes=0x400)
            return st

        with mock.patch.object(Path, "lstat", fake_lstat_root):
            cres = cleaner.execute_clean_after_backup(good_manifest, str(self.la), Path(self.backup_base))
        self.assertEqual(cres["deleted_file_count"], 0)
        self.assertEqual(cres["skipped_modified"], 1)
        self.assertTrue(cres["cache_roots_preserved"])

        for rel, data in self.allow_files.items():
            self.assertTrue((self.la / Path(rel)).exists())
        self.assertEqual((external_dir / "important.bin").read_bytes(), b"EXTERNAL_IMPORTANT_DATA")
        self.assertEqual(link_child.read_bytes(), b"SHOULD_BE_SKIPPED_AS_LINK")
        link_child.unlink()
        self._assert_decoys_and_pso_intact()

    def test_10_insufficient_disk_space_refused_exit_2_zero_write(self):
        token = safety.scan_clean_candidates(str(self.la), list(safety.CANONICAL_GROUPS))["confirm_token"]
        usage_type = type(shutil.disk_usage(str(self.backup_base)))
        fake_usage = usage_type(total=10**12, used=10**12 - 1024, free=1024)
        with self._env_cli(), mock.patch.object(safety.shutil, "disk_usage", return_value=fake_usage):
            code, out, err = self._call_cli([
                "apply", "--backup-dir", str(self.backup_base), "--confirm-token", token, "--format", "json"
            ])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("空间不足", err)
        self.assertEqual(list(self.backup_base.iterdir()), [])
        for rel, data in self.allow_files.items():
            self.assertEqual((self.la / Path(rel)).read_bytes(), data)

    def test_11_clean_report_redaction_and_no_unredacted_backup_path_in_stdout(self):
        with self._env_cli():
            code, out, _ = self._call_cli(["plan", "--format", "markdown"])
            self.assertEqual(code, 0)
            self.assertIn("M1 通用缓存清理预览", out)
            self.assertIn("CLEAN-", out)
            self.assertNotIn(str(self.la), out, "Markdown 报告应脱敏，不含原始 LOCALAPPDATA 路径")
            self.assertNotIn(str(self.game_root), out)

            tok = safety.scan_clean_candidates(str(self.la), list(safety.CANONICAL_GROUPS))["confirm_token"]
            code_a, out_a, err_a = self._call_cli([
                "apply", "--backup-dir", str(self.backup_base), "--confirm-token", tok, "--format", "markdown"
            ])
            self.assertEqual(code_a, 0)
            self.assertIn("纯增量", out_a)
            self.assertNotIn(str(self.backup_base), out_a, "stdout 报告不得出现真实备份目录路径（仅 stderr 终端提示）")
            self.assertIn("备份目录", err_a)

    def test_12_ast_clean_module_exact_set_and_cleaner_no_shutil_no_open(self):
        import ast
        scripts_dir = SKILL_ROOT / "scripts"
        py_names = {p.name for p in scripts_dir.glob("clean_*.py")}
        self.assertEqual(py_names, {"clean_backup.py", "clean_cache.py", "clean_cleaner.py", "clean_report_clean.py", "clean_restore.py", "clean_safety.py"})
        tree = ast.parse((scripts_dir / "clean_cleaner.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                self.assertFalse(any(n.split(".")[0] == "shutil" for n in names), "cleaner.py 禁止导入 shutil")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotEqual(node.func.id, "open", "cleaner.py 禁止调用 open()")
        self._assert_decoys_and_pso_intact()


class _StatProxy:
    """Wrap os.stat_result overriding selected fields while supporting tuple indexing/unpacking."""

    def __init__(self, base_st, **overrides):
        self._st = base_st
        for k in ("st_mode", "st_ino", "st_dev", "st_nlink", "st_uid", "st_gid", "st_size", "st_atime", "st_mtime", "st_ctime", "st_atime_ns", "st_mtime_ns", "st_ctime_ns", "st_file_attributes"):
            setattr(self, k, overrides.get(k, getattr(base_st, k, 0)))
        self._values = (
            self.st_mode, self.st_ino, self.st_dev, self.st_nlink, self.st_uid, self.st_gid,
            self.st_size, int(self.st_atime), int(self.st_mtime), int(self.st_ctime),
        )

    def __getitem__(self, idx):
        return self._values[idx]

    def __iter__(self):
        return iter(self._values)

    def __len__(self):
        return len(self._values)


if __name__ == "__main__":
    unittest.main()
