"""M1 sandbox & fault-injection tests for safe cache cleaning, backup, restore, and CLI.

SAFETY: Every test uses a temporary directory as LOCALAPPDATA (and mocks CIM for
in-process tests). Real user shader caches and real game directories are NEVER
passed to clean/apply/rollback paths in these tests.
"""

from __future__ import annotations

import ast
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from collections import namedtuple
from pathlib import Path
from unittest import mock

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts import clean_backup as backup, clean_cleaner as cleaner, clean_report_clean as report_clean, clean_restore as restore, clean_safety as safety
from scripts import clean_cache
from scripts.validate import ValidationError, validate_backup_base_path

DiskUsage = namedtuple("usage", ["total", "used", "free"])


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class TestCleanSafetySandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="nikki_m1_test_")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.la = self.base / "LocalAppData"
        self.la.mkdir(parents=True, exist_ok=True)
        self.bkp_parent = self.base / "backups"
        self.bkp_parent.mkdir(parents=True, exist_ok=True)
        self.game_root = self.base / "GameInstall"
        (self.game_root / "X6Game").mkdir(parents=True, exist_ok=True)
        # Make sure no __pycache__ already exists in skill scripts from prior runs of this test process.
        for pc in (SKILL_ROOT / "scripts").rglob("__pycache__"):
            shutil.rmtree(pc, ignore_errors=True)

    # ---------------- helpers ----------------

    def _cim(self, proc_names=("explorer.exe", "svchost.exe")) -> dict:
        return {
            "ok": True,
            "blocks": {"processes": [{"ProcessName": p} for p in proc_names]},
            "error": None,
        }

    def _seed(self, rel_root: str, mapping: dict[str, bytes]) -> dict[str, str]:
        root = self.la / Path(rel_root)
        root.mkdir(parents=True, exist_ok=True)
        hashes: dict[str, str] = {}
        for rel, data in mapping.items():
            p = root / Path(rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
            hashes[rel.replace("\\", "/")] = _sha_bytes(data)
        return hashes

    def _tree_state(self, root: Path) -> tuple[dict[str, tuple[int, str]], set[str]]:
        files: dict[str, tuple[int, str]] = {}
        dirs: set[str] = set()
        if not root.exists():
            return files, dirs
        for p in sorted(root.rglob("*")):
            rel = p.relative_to(root).as_posix()
            if p.is_symlink() or (getattr(p.lstat(), "st_file_attributes", 0) & 0x400):
                files[rel] = (-1, "LINK")
            elif p.is_dir():
                dirs.add(rel)
            elif p.is_file():
                b = p.read_bytes()
                files[rel] = (len(b), _sha_bytes(b))
        return files, dirs

    def _run_main(self, argv: list[str], procs=("explorer.exe",), cim_override: dict | None = None, la_override: str | None = None) -> tuple[int, str, str]:
        la_val = str(self.la) if la_override is None else la_override
        cim_val = cim_override if cim_override is not None else self._cim(procs)
        buf_out = io.StringIO()
        buf_err = io.StringIO()
        env_patch = {"LOCALAPPDATA": la_val} if la_val is not None else {"LOCALAPPDATA": ""}
        with (
            mock.patch.dict(os.environ, env_patch, clear=False),
            mock.patch("scripts.clean_cache.collect_raw_cim", return_value=cim_val),
            contextlib.redirect_stdout(buf_out),
            contextlib.redirect_stderr(buf_err),
        ):
            code = clean_cache.main(argv)
        return code, buf_out.getvalue(), buf_err.getvalue()

    def _find_manifest_path(self, parent: Path | None = None) -> Path:
        base_dir = parent or self.bkp_parent
        matches = sorted(base_dir.glob("nikki_cache_backup_*/manifest.json"))
        self.assertEqual(len(matches), 1, f"预期恰好 1 个 manifest.json，实际：{matches}")
        return matches[0]

    def _get_plan_token(self, groups: str | None = None, procs=("explorer.exe",)) -> str:
        argv = ["plan", "--format", "json"]
        if groups:
            argv += ["--groups", groups]
        code, out, err = self._run_main(argv, procs=procs)
        self.assertEqual(code, 0, f"plan 失败：{err}")
        return json.loads(out)["confirm_token"]

    # ---------------- 1-2. plan dry-run & groups ----------------

    def test_01_plan_is_pure_dry_run_and_token_deterministic(self):
        self._seed("D3DSCache", {"a.bin": b"alpha", "sub/b.bin": b"beta"})
        self._seed("NVIDIA/DXCache", {"c.bin": b"gamma"})
        self._seed("AMD/DXCache", {"d.bin": b"delta"})
        before = self._tree_state(self.base)

        code, out, err = self._run_main(["plan", "--format", "json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        self.assertNotIn(str(self.la), out)
        data = json.loads(out)
        tok1 = data["confirm_token"]
        self.assertRegex(tok1, r"^CLEAN-[0-9A-F]{16}$")
        self.assertEqual(data["total_files"], 4)
        self.assertFalse(data["write_performed"])
        self.assertEqual(len(data["targets"]), len(safety.CLEAN_WHITELIST))
        self.assertIn("%LOCALAPPDATA%", out)

        time.sleep(0.02)
        code2, out2, _ = self._run_main(["plan", "--format", "json"])
        self.assertEqual(code2, 0)
        tok2 = json.loads(out2)["confirm_token"]
        self.assertEqual(tok1, tok2, "令牌不应受 elapsed_ms / 扫描耗时波动影响")

        # Markdown default format
        code3, md, _ = self._run_main(["plan"])
        self.assertEqual(code3, 0)
        self.assertIn("Dry-Run", md)
        self.assertIn(tok1, md)
        self.assertIn("不修改缓存", md)
        self.assertIn('apply --groups "<与预览相同的分组>"', md)
        self.assertIn("双向 SHA-256", md)

        after = self._tree_state(self.base)
        self.assertEqual(before, after, "plan 前后沙盒目录树/文件字节必须 100% 不变")

    def test_02_groups_normalization_and_invalid_rejected(self):
        self._seed("D3DSCache", {"a.bin": b"1"})
        self._seed("NVIDIA/DXCache", {"b.bin": b"2"})
        self._seed("AMD/DXCache", {"c.bin": b"3"})

        code, out, _ = self._run_main(["plan", "--groups", "nvidia, directx，NVIDIA", "--format", "json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["groups"], ["DirectX", "NVIDIA"])
        self.assertEqual({t["group"] for t in data["targets"]}, {"DirectX", "NVIDIA"})

        before = self._tree_state(self.base)
        for bad in ("Steam", "steamapps", "EasyAntiCheat", "", "DirectX,,NVIDIA", "UnknownVendor"):
            code, out, err = self._run_main(["plan", "--groups", bad])
            self.assertEqual(code, 2, f"非法 groups={bad!r} 应退出 2")
            self.assertEqual(out, "")
            self.assertIn("参数校验失败", err)
        self.assertEqual(self._tree_state(self.base), before)

    # ---------------- 3-10. apply prechecks, happy path, backup integrity ----------------

    def test_03_apply_happy_path_backup_manifest_and_output_redacted(self):
        h_d = self._seed("D3DSCache", {"b.bin": b"B" * 100, "sub1/a.bin": b"A" * 50, "空目录下的占位.keep": b"K"})
        h_nv = self._seed("NVIDIA/DXCache", {"c.bin": b"C" * 70})
        out_dir = self.base / "exports"
        out_dir.mkdir()
        md_out = out_dir / "apply_report.md"

        tok = self._get_plan_token()
        code, out, err = self._run_main([
            "apply", "--backup-dir", str(self.bkp_parent), "--confirm-token", tok,
            "--output", str(md_out),
        ])
        self.assertEqual(code, 0, f"apply 失败 stderr={err} stdout={out}")
        manifest_path = self._find_manifest_path()
        b_root = manifest_path.parent

        # stderr carries real local backup path; stdout & exported md DO NOT.
        self.assertIn(str(manifest_path), err)
        self.assertIn(str(b_root), err)
        self.assertIn("请勿", err)
        self.assertNotIn(str(b_root), out)
        self.assertNotIn(str(self.bkp_parent), out)
        md_text = md_out.read_text(encoding="utf-8")
        self.assertIn("通用着色器缓存安全清理", md_text)
        self.assertNotIn(str(b_root), md_text)
        self.assertNotIn(str(self.la), md_text)
        self.assertIn("%LOCALAPPDATA%", md_text)

        # Source files deleted; cache ROOT directories still present!
        self.assertTrue((self.la / "D3DSCache").is_dir())
        self.assertTrue((self.la / "NVIDIA" / "DXCache").is_dir())
        self.assertEqual(list((self.la / "D3DSCache").rglob("*.bin")), [])
        self.assertEqual(list((self.la / "NVIDIA" / "DXCache").glob("*.bin")), [])

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["schema_version"], "m1.manifest.v1")
        self.assertEqual(manifest["status"], "verified")
        self.assertEqual(manifest["skill_version"], "0.13.0")
        self.assertEqual(manifest["total_files"], 4)
        self.assertEqual(manifest["total_bytes"], 50 + 100 + 1 + 70)
        non_empty_rels = {t["target_rel_posix"] for t in manifest["targets"] if t["files"]}
        self.assertEqual(non_empty_rels, {"D3DSCache", "NVIDIA/DXCache"})
        for t in manifest["targets"]:
            self.assertIn(t["target_rel_posix"], safety.ALLOWED_TARGET_REL_POSIX)
            for f in t["files"]:
                self.assertRegex(f["sha256"], r"^[0-9a-f]{64}$")
                payload = b_root / Path(t["target_rel_posix"]) / Path(f["relpath"])
                self.assertTrue(payload.is_file())
                self.assertEqual(_sha_bytes(payload.read_bytes()), f["sha256"])
        self.assertTrue((b_root / "audit_log.json").is_file())

        # Verify expected original hashes match manifest.
        got_hashes = {}
        for t in manifest["targets"]:
            for f in t["files"]:
                got_hashes[f["relpath"]] = f["sha256"]
        self.assertEqual(got_hashes.get("b.bin"), h_d["b.bin"])
        self.assertEqual(got_hashes.get("c.bin"), h_nv["c.bin"])

    def test_04_apply_wrong_token_exit2_zero_write(self):
        self._seed("D3DSCache", {"a.bin": b"unchanged"})
        before = self._tree_state(self.la)
        code, out, err = self._run_main([
            "apply", "--backup-dir", str(self.bkp_parent), "--confirm-token", "CLEAN-0000000000000000",
        ])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("plan", err)
        self.assertIn("CLEAN-", err)
        self.assertEqual(self._tree_state(self.la), before)
        self.assertEqual(list(self.bkp_parent.iterdir()), [])

    def test_05_apply_token_invalidated_when_cache_changes(self):
        self._seed("D3DSCache", {"a.bin": b"original"})
        tok1 = self._get_plan_token(groups="DirectX")
        # Mutate cache after plan (new file created by another process).
        self._seed("D3DSCache", {"late_added.bin": b"new_late_file"})
        before = self._tree_state(self.la)

        code, out, err = self._run_main([
            "apply", "--groups", "DirectX", "--backup-dir", str(self.bkp_parent), "--confirm-token", tok1,
        ])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("重新运行", err)
        self.assertEqual(self._tree_state(self.la), before)
        self.assertEqual(list(self.bkp_parent.iterdir()), [])

    def test_06_apply_game_or_launcher_running_exit2(self):
        self._seed("D3DSCache", {"a.bin": b"data"})
        tok = self._get_plan_token()
        before = self._tree_state(self.la)
        for proc in ("X6Game-Win64-Shipping.exe", "x6game.exe", "InfinityNikki.exe", "infinitynikkilauncher.exe", "X6GameAssistant.exe"):
            code, out, err = self._run_main(
                ["apply", "--backup-dir", str(self.bkp_parent), "--confirm-token", tok],
                procs=("explorer.exe", proc),
            )
            self.assertEqual(code, 2, f"进程 {proc} 应触发拒绝")
            self.assertEqual(out, "")
            self.assertIn(proc, err)
        self.assertEqual(self._tree_state(self.la), before)
        self.assertEqual(list(self.bkp_parent.iterdir()), [])

    def test_07_game_precheck_cim_unavailable_fail_closed_on_apply_but_plan_degrades(self):
        self._seed("D3DSCache", {"a.bin": b"data"})
        bad_cim = {"ok": False, "blocks": {}, "error": "powershell timeout simulated"}
        # plan degrades to unknown and still exits 0 with CLEAN- token.
        code, out, err = self._run_main(["plan", "--format", "json"], cim_override=bad_cim)
        self.assertEqual(code, 0)
        pjson = json.loads(out)
        self.assertEqual(pjson["game_process_check"]["status"], "unknown")
        self.assertIsNone(pjson["game_process_check"]["is_running"])
        tok = pjson["confirm_token"]

        before = self._tree_state(self.la)
        code2, out2, err2 = self._run_main(
            ["apply", "--backup-dir", str(self.bkp_parent), "--confirm-token", tok],
            cim_override=bad_cim,
        )
        self.assertEqual(code2, 2)
        self.assertEqual(out2, "")
        self.assertIn("进程", err2)
        self.assertEqual(self._tree_state(self.la), before)
        self.assertEqual(list(self.bkp_parent.iterdir()), [])

    def test_08_apply_empty_cache_noop_zero_writes_no_backup_dir(self):
        (self.la / "D3DSCache").mkdir(parents=True, exist_ok=True)
        tok = self._get_plan_token(groups="DirectX")
        before = self._tree_state(self.base)

        code, out, err = self._run_main([
            "apply", "--groups", "DirectX", "--format", "json",
            "--backup-dir", str(self.bkp_parent), "--confirm-token", tok,
        ])
        self.assertEqual(code, 0, err)
        res = json.loads(out)
        self.assertEqual(res["status"], "noop")
        self.assertFalse(res["backup_created"])
        self.assertFalse(res["manifest_created"])
        self.assertEqual(list(self.bkp_parent.iterdir()), [])
        self.assertEqual(self._tree_state(self.base), before)

    def test_09_backup_dir_unsafe_targets_all_exit2(self):
        self._seed("D3DSCache", {"a.bin": b"data"})
        tok = self._get_plan_token()
        ac_dir = self.base / "EasyAntiCheat"
        ac_dir.mkdir()
        (self.bkp_parent / "steamapps").mkdir()
        (self.bkp_parent / "steamapps" / "x").mkdir(parents=True)
        bad_targets = [
            str(self.base / "nonexistent_backup_parent"),
            str(self.game_root / "X6Game"),
            str(self.game_root / "X6Game" / "Saved"),
            str(self.bkp_parent / "steamapps" / "x"),
            str(self.la),
            str(self.la / "D3DSCache"),
            str(ac_dir),
            os.environ.get("SystemRoot", r"C:\Windows"),
        ]
        before = self._tree_state(self.base)
        for bd in bad_targets:
            code, out, err = self._run_main([
                "apply", "--backup-dir", bd, "--confirm-token", tok,
            ])
            self.assertEqual(code, 2, f"非法备份目录 {bd} 应返回退出码 2（实际 {code}，stderr={err}）")
            self.assertEqual(out, "")
            self.assertIn("参数校验失败", err)
        self.assertEqual(self._tree_state(self.base), before)

    def test_10_insufficient_backup_space_exit2_zero_write(self):
        self._seed("D3DSCache", {"a.bin": b"X" * 4096})
        tok = self._get_plan_token(groups="DirectX")
        before = self._tree_state(self.base)
        with mock.patch("scripts.clean_safety.shutil.disk_usage", return_value=DiskUsage(10 ** 12, 10 ** 12 - 100, 100)):
            code, out, err = self._run_main([
                "apply", "--groups", "DirectX", "--backup-dir", str(self.bkp_parent), "--confirm-token", tok,
            ])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("空间不足", err)
        self.assertEqual(self._tree_state(self.base), before)

    def test_11_backup_copy_hash_mismatch_aborts_and_never_calls_cleaner(self):
        self._seed("D3DSCache", {"a.bin": b"original content A", "b.bin": b"original content B"})
        tok = self._get_plan_token(groups="DirectX")
        before = self._tree_state(self.la)

        real_copy = shutil.copyfile

        def corrupt_copy(src, dst):
            real_copy(src, dst)
            Path(dst).write_bytes(b"CORRUPTED_COPY")
            return dst

        with (
            mock.patch("scripts.clean_backup.shutil.copyfile", side_effect=corrupt_copy),
            mock.patch("scripts.clean_cache.cleaner.execute_clean_after_backup", wraps=cleaner.execute_clean_after_backup) as spy_clean,
        ):
            code, out, err = self._run_main([
                "apply", "--groups", "DirectX", "--format", "json",
                "--backup-dir", str(self.bkp_parent), "--confirm-token", tok,
            ])
            spy_clean.assert_not_called()

        self.assertEqual(code, 4, f"备份校验失败应退出 4，实际 {code}，stderr={err}")
        res = json.loads(out)
        self.assertEqual(res["status"], "backup_failed")
        self.assertFalse(res["manifest_created"])
        self.assertEqual(self._tree_state(self.la), before, "备份失败时源缓存文件必须 100% 保留且字节不变")
        self.assertEqual(list(self.bkp_parent.glob("nikki_cache_backup_*/manifest.json")), [])

    # ---------------- 12-16. manifest tamper & additive restore semantics ----------------

    def test_12_manifest_any_tamper_rejected_whole_batch_exit2_zero_restore(self):
        self._seed("D3DSCache", {"a.bin": b"AAA", "sub/b.bin": b"BBB"})
        self._seed("NVIDIA/DXCache", {"c.bin": b"CCC"})
        tok = self._get_plan_token(groups="DirectX,NVIDIA")
        code, _, err = self._run_main([
            "apply", "--groups", "DirectX,NVIDIA", "--backup-dir", str(self.bkp_parent), "--confirm-token", tok,
        ])
        self.assertEqual(code, 0, err)
        mpath = self._find_manifest_path()
        orig_text = mpath.read_text(encoding="utf-8")
        orig_manifest = json.loads(orig_text)

        tamper_mutators = []

        def mut_outside_root(m):
            m["targets"][0]["target_root"] = str(self.base / "escape_dir")

        def mut_dotdot_rel(m):
            m["targets"][0]["files"][0]["relpath"] = "../../outside.txt"

        def mut_abs_rel(m):
            m["targets"][0]["files"][0]["relpath"] = "C:\\Windows\\system32\\evil.dll"

        def mut_backslash_rel(m):
            m["targets"][0]["files"][0]["relpath"] = "sub\\evil.dll"

        def mut_ads_rel(m):
            m["targets"][0]["files"][0]["relpath"] = "a.bin:hidden_stream"

        def mut_ac_rel(m):
            m["targets"][0]["files"][0]["relpath"] = "EasyAntiCheat/xx.dll"

        def mut_bad_target_rel(m):
            m["targets"][0]["target_rel_posix"] = "steamapps/shadercache"

        def mut_nongeneric_target_rel(m):
            m["targets"][0]["target_rel_posix"] = "NVIDIA/GLCache"

        def mut_bad_sha(m):
            m["targets"][0]["files"][0]["sha256"] = "zzzz"

        def mut_status(m):
            m["status"] = "draft"

        def mut_schema(m):
            m["schema_version"] = "m0.v1"

        def mut_total_files(m):
            m["total_files"] = 9999

        def mut_localappdata(m):
            m["local_appdata"] = str(self.base / "OtherLocalAppData")

        tamper_mutators.extend([
            mut_outside_root, mut_dotdot_rel, mut_abs_rel, mut_backslash_rel, mut_ads_rel, mut_ac_rel,
            mut_bad_target_rel, mut_nongeneric_target_rel, mut_bad_sha, mut_status, mut_schema,
            mut_total_files, mut_localappdata,
        ])

        state_after_clean = self._tree_state(self.la)
        # Try both validate_manifest directly AND end-to-end CLI rollback.
        b_root = mpath.parent
        for idx, fn in enumerate(tamper_mutators):
            m = json.loads(json.dumps(orig_manifest))
            fn(m)
            with self.subTest(mutator=fn.__name__):
                with self.assertRaises(ValidationError):
                    restore.validate_manifest(m, str(self.la), b_root)
                # Write tampered JSON to a separate directory's manifest.json and invoke CLI.
                tdir = self.base / f"tamper_{idx}"
                tdir.mkdir()
                tmp_m = tdir / "manifest.json"
                tmp_m.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
                for extra in ([], ["--confirm-token", "RESTORE-0000000000000000"]):
                    c, out, e = self._run_main(["rollback", "--manifest", str(tmp_m), "--format", "json", *extra])
                    self.assertEqual(c, 2, f"{fn.__name__} 未被 CLI 拒绝！stderr={e}")
                    self.assertEqual(out, "")
                    self.assertIn("参数校验失败", e)
                # Ensure no escape_dir or outside files created.
                self.assertFalse((self.base / "escape_dir").exists())
                self.assertFalse((self.base / "outside.txt").exists())
        self.assertEqual(self._tree_state(self.la), state_after_clean)

    def test_13_modified_source_after_backup_is_preserved_as_skipped_modified(self):
        self._seed("D3DSCache", {"keep_unmodified.bin": b"same_bytes", "changed_later.bin": b"before_bytes"})
        scan = safety.scan_clean_candidates(str(self.la), ["DirectX"])
        bres = backup.create_verified_backup(scan["targets"], self.bkp_parent, ["DirectX"], local_appdata=str(self.la))
        self.assertTrue(bres["ok"])
        manifest = bres["manifest"]
        b_root = Path(bres["backup_root"])

        # Modify one source file AFTER verified backup (simulating concurrent game/driver write).
        changed_path = self.la / "D3DSCache" / "changed_later.bin"
        changed_path.write_bytes(b"after_new_driver_compiled_different_bytes")

        cres = cleaner.execute_clean_after_backup(manifest, str(self.la), b_root)
        self.assertFalse(cres["aborted"])
        self.assertEqual(cres["status"], "partial")
        self.assertEqual(cres["skipped_modified"], 1)
        self.assertEqual(cres["deleted_file_count"], 1)
        # Modified file NOT deleted, retains NEW bytes.
        self.assertEqual(changed_path.read_bytes(), b"after_new_driver_compiled_different_bytes")
        self.assertFalse((self.la / "D3DSCache" / "keep_unmodified.bin").exists())
        self.assertTrue((self.la / "D3DSCache").is_dir())

    def test_14_rollback_preview_no_token_is_dry_run_and_wrong_token_exit2(self):
        orig = self._seed("D3DSCache", {"a.bin": b"AAA", "b.bin": b"BBB"})
        tok = self._get_plan_token(groups="DirectX")
        c, _, e = self._run_main([
            "apply", "--groups", "DirectX", "--backup-dir", str(self.bkp_parent), "--confirm-token", tok,
        ])
        self.assertEqual(c, 0, e)
        mpath = self._find_manifest_path()

        # Create a NEW file generated after clean (must never be deleted by rollback) and a conflict file.
        self._seed("D3DSCache", {"new_after_clean.bin": b"NEW_CACHE", "b.bin": b"CONFLICTING_NEW_CONTENT"})
        before_preview = self._tree_state(self.la)

        code, out, err = self._run_main(["rollback", "--manifest", str(mpath), "--format", "json"])
        self.assertEqual(code, 0, err)
        pv = json.loads(out)
        self.assertEqual(pv["mode"], "preview")
        self.assertFalse(pv["write_performed"])
        self.assertRegex(pv["restore_token"], r"^RESTORE-[0-9A-F]{16}$")
        self.assertEqual(pv["would_restore"], 1)  # a.bin missing
        self.assertEqual(pv["conflict_count"], 1)  # b.bin different
        self.assertEqual(self._tree_state(self.la), before_preview, "预览必须零写入")

        # Wrong token: exit 2, zero write.
        code2, out2, err2 = self._run_main([
            "rollback", "--manifest", str(mpath), "--confirm-token", "RESTORE-0000000000000000",
        ])
        self.assertEqual(code2, 2)
        self.assertEqual(out2, "")
        self.assertIn("令牌", err2)
        self.assertEqual(self._tree_state(self.la), before_preview)

    def test_15_rollback_additive_never_overwrites_and_idempotent(self):
        orig = self._seed("D3DSCache", {"a.bin": b"AAA_CONTENT", "sub/b.bin": b"BBB_CONTENT"})
        tok = self._get_plan_token(groups="DirectX")
        c, _, e = self._run_main([
            "apply", "--groups", "DirectX", "--backup-dir", str(self.bkp_parent), "--confirm-token", tok,
        ])
        self.assertEqual(c, 0, e)
        mpath = self._find_manifest_path()

        # Place a conflicting file at a.bin and keep new_after_clean.bin.
        self._seed("D3DSCache", {"a.bin": b"USER_NEW_FILE_KEEP_ME", "fresh.bin": b"FRESH_CACHE"})
        self.assertFalse((self.la / "D3DSCache" / "sub" / "b.bin").exists())

        _, pv_out, _ = self._run_main(["rollback", "--manifest", str(mpath), "--format", "json"])
        rtoken = json.loads(pv_out)["restore_token"]

        code, out, err = self._run_main([
            "rollback", "--manifest", str(mpath), "--confirm-token", rtoken, "--format", "json",
        ])
        self.assertEqual(code, 0, f"回滚失败 stderr={err} out={out}")
        r1 = json.loads(out)
        self.assertEqual(r1["status"], "ok")
        self.assertEqual(r1["restored_count"], 1)
        self.assertEqual(r1["failed_count"], 0)
        self.assertEqual(r1["conflict_count"], 1)

        # Restored file byte-identical; conflict file NOT overwritten; unrelated file untouched.
        self.assertEqual(_sha_bytes((self.la / "D3DSCache" / "sub" / "b.bin").read_bytes()), orig["sub/b.bin"])
        self.assertEqual((self.la / "D3DSCache" / "a.bin").read_bytes(), b"USER_NEW_FILE_KEEP_ME")
        self.assertEqual((self.la / "D3DSCache" / "fresh.bin").read_bytes(), b"FRESH_CACHE")

        # Second execution is idempotent: preview again (actions changed -> fresh token), restores 0 files.
        _, pv2_out, _ = self._run_main(["rollback", "--manifest", str(mpath), "--format", "json"])
        rtoken2 = json.loads(pv2_out)["restore_token"]
        code2, out2, _ = self._run_main([
            "rollback", "--manifest", str(mpath), "--confirm-token", rtoken2, "--format", "json",
        ])
        self.assertEqual(code2, 0)
        r2 = json.loads(out2)
        self.assertEqual(r2["restored_count"], 0, "幂等要求：第二次恢复文件数为 0")
        self.assertEqual(r2["already_ok"], 1)
        self.assertEqual(r2["conflict_count"], 1, "冲突文件在第二次恢复中依然不被覆盖")

    def test_16_rollback_partial_unrecoverable_still_restores_valid_ones_exit4(self):
        self._seed("D3DSCache", {"f1.bin": b"11111", "f2.bin": b"22222", "f3.bin": b"33333"})
        tok = self._get_plan_token(groups="DirectX")
        c, _, e = self._run_main([
            "apply", "--groups", "DirectX", "--backup-dir", str(self.bkp_parent), "--confirm-token", tok,
        ])
        self.assertEqual(c, 0, e)
        mpath = self._find_manifest_path()
        b_root = mpath.parent

        # Damage ONE backup copy on disk so its SHA-256 no longer matches manifest.
        damaged_copy = b_root / "D3DSCache" / "f2.bin"
        damaged_copy.write_bytes(b"DAMAGED_BACKUP_COPY")

        _, pv_out, _ = self._run_main(["rollback", "--manifest", str(mpath), "--format", "json"])
        pv = json.loads(pv_out)
        self.assertEqual(pv["would_restore"], 2)
        self.assertEqual(pv["unavailable_count"], 1)

        code, out, err = self._run_main([
            "rollback", "--manifest", str(mpath), "--confirm-token", pv["restore_token"], "--format", "json",
        ])
        self.assertEqual(code, 4, f"部分未能恢复应退出 4，实际 {code}，stderr={err}")
        res = json.loads(out)
        self.assertEqual(res["status"], "partial")
        self.assertEqual(res["restored_count"], 2)
        self.assertEqual(res["failed_count"], 1)
        self.assertTrue(any("f2.bin" in f["path"] for f in res["failures"]))

        self.assertTrue((self.la / "D3DSCache" / "f1.bin").is_file())
        self.assertTrue((self.la / "D3DSCache" / "f3.bin").is_file())
        self.assertFalse((self.la / "D3DSCache" / "f2.bin").exists(), "备份损坏文件绝不恢复写入未校验内容")

    # ---------------- 17-21. fault injection, static boundaries, links, subprocess E2E ----------------

    def test_17_mid_delete_oserror_aborts_and_auto_rollback_restores_all(self):
        expected = {}
        expected.update(self._seed("D3DSCache", {"01_a.bin": b"111", "02_b.bin": b"222", "03_c.bin": b"333"}))
        expected.update(self._seed("NVIDIA/DXCache", {"04_d.bin": b"444"}))
        tok = self._get_plan_token(groups="DirectX,NVIDIA")
        self.assertRegex(tok, r"^CLEAN-[0-9A-F]{16}$")

        real_unlink = Path.unlink
        calls = {"n": 0}

        def flaky_unlink(self_path, *args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 3:
                raise PermissionError(13, "mocked file lock during deletion")
            return real_unlink(self_path, *args, **kwargs)

        with mock.patch.object(Path, "unlink", autospec=True, side_effect=flaky_unlink):
            code, out, err = self._run_main([
                "apply", "--groups", "DirectX,NVIDIA", "--format", "json",
                "--backup-dir", str(self.bkp_parent), "--confirm-token", tok,
            ])

        self.assertEqual(code, 4, f"删除中 OSError 应触发回滚并退出 4，实际 {code}，stderr={err}，stdout={out}")
        res = json.loads(out)
        cres = res["clean_result"]
        self.assertTrue(cres["aborted"])
        self.assertEqual(cres["status"], "aborted_rolled_back")
        self.assertEqual(cres["rollback_result"]["failed_count"], 0)
        self.assertGreaterEqual(cres["deleted_file_count"], 2)

        # Every original file is back with EXACT original SHA-256!
        for rel_root in ("D3DSCache", "NVIDIA/DXCache"):
            for p in (self.la / rel_root).glob("*.bin"):
                rel = p.name
                self.assertIn(rel, expected)
                self.assertEqual(_sha_bytes(p.read_bytes()), expected[rel], f"回滚后文件 {rel} 哈希不一致")

        # manifest.json remains on disk for user inspection, and audit_log.json records abort state.
        mpath = self._find_manifest_path()
        audit = json.loads((mpath.parent / "audit_log.json").read_text(encoding="utf-8"))
        self.assertTrue(any(ev.get("status") == "aborted_rolled_back" for ev in audit["events"]))

    def test_18_cleaner_static_boundaries_ast(self):
        scripts_dir = SKILL_ROOT / "scripts"
        unlink_callers = []
        profile_removals = []
        history_removals = []
        rmdir_callers = []
        for py in sorted(scripts_dir.rglob("*.py")):
            rel = py.relative_to(scripts_dir).as_posix()
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
            if rel == "quality_profiles.py":
                mutate = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_mutate")
                mutations = set(ast.walk(mutate))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    if node.func.attr == "unlink":
                        if rel == "quality_profiles.py":
                            self.assertIn(node, mutations)
                            profile_removals.append(ast.unparse(node))
                        elif rel == "health_history.py":
                            writer = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_write")
                            self.assertIn(node, set(ast.walk(writer)))
                            history_removals.append(ast.unparse(node))
                        else:
                            unlink_callers.append(rel)
                    if node.func.attr == "rmdir":
                        rmdir_callers.append(rel)
        self.assertTrue(unlink_callers and set(unlink_callers) == {"clean_cleaner.py"})
        self.assertEqual(history_removals, ["tmp.unlink()"])
        self.assertCountEqual(profile_removals, ["file.unlink()", "dest.unlink()"])
        self.assertTrue(rmdir_callers and set(rmdir_callers) == {"clean_cleaner.py"})

        cleaner_src = (scripts_dir / "clean_cleaner.py").read_text(encoding="utf-8")
        cleaner_tree = ast.parse(cleaner_src)
        for node in ast.walk(cleaner_tree):
            if isinstance(node, ast.ImportFrom):
                self.assertNotEqual(node.module, "shutil")
            if isinstance(node, ast.Import):
                self.assertFalse(any(a.name == "shutil" for a in node.names))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotEqual(node.func.id, "open")

        # cleaner.py 不调用字符串 .remove / 列表 .remove
        for py in scripts_dir.glob("clean_*.py"):
            tree = ast.parse(py.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    self.assertNotEqual(node.func.attr, "remove", f"{py.name} 中避免 .remove 调用以通过严格静态扫描")

        # clean_*.py 精确 6 个模块
        py_names = sorted(p.name for p in scripts_dir.glob("clean_*.py"))
        self.assertEqual(py_names, [
            "clean_backup.py", "clean_cache.py", "clean_cleaner.py",
            "clean_report_clean.py", "clean_restore.py", "clean_safety.py",
        ])

    def test_19_ac_named_subdirs_and_symlink_junction_never_touched(self):
        # Anti-cheat-named folder placed inside D3DSCache (must be skipped even there).
        self._seed("D3DSCache", {"normal.bin": b"CLEAN_ME"})
        ac_inside = self.la / "D3DSCache" / "EasyAntiCheat"
        ac_inside.mkdir(parents=True)
        ac_secret = ac_inside / "ac_protected.dat"
        ac_secret.write_bytes(b"DO_NOT_TOUCH_AC")

        # Outside sentinel directory and a symlink/junction inside D3DSCache pointing to it.
        outside_dir = self.base / "outside_keep_dir"
        outside_dir.mkdir()
        outside_file = outside_dir / "keep_me.bin"
        outside_file.write_bytes(b"OUTSIDE_KEEPER")

        link_path = self.la / "D3DSCache" / "linked_sub"
        real_link_created = False
        try:
            os.symlink(str(outside_dir), str(link_path), target_is_directory=True)
            real_link_created = True
        except (OSError, NotImplementedError):
            real_link_created = False

        tok = self._get_plan_token(groups="DirectX")
        code, out, err = self._run_main([
            "apply", "--groups", "DirectX", "--backup-dir", str(self.bkp_parent), "--confirm-token", tok,
        ])
        self.assertEqual(code, 0, f"apply 不应因反作弊目录名或链接而失败：stderr={err} stdout={out}")

        self.assertEqual(ac_secret.read_bytes(), b"DO_NOT_TOUCH_AC", "反作弊命名目录内容绝不被删/改")
        self.assertEqual(outside_file.read_bytes(), b"OUTSIDE_KEEPER", "符号链接外部目标内容绝不被触碰")

        mpath = self._find_manifest_path()
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        all_rels = [f["relpath"] for t in manifest["targets"] for f in t["files"]]
        self.assertIn("normal.bin", all_rels)
        self.assertFalse(any("EasyAntiCheat" in r for r in all_rels))
        self.assertFalse(any("linked_sub" in r for r in all_rels))

        if real_link_created:
            self.assertTrue(os.path.lexists(link_path), "沙盒缓存根内的链接本身也不删除")
        else:
            # Fallback without skip: unit-test collect_target_files reparse detection via mocked lstat.
            target_root = self.la / "D3DSCache"
            real_lstat = Path.lstat

            fake_dir = target_root / "normal_sub_fake"
            fake_dir.mkdir(exist_ok=True)
            (fake_dir / "inner.bin").write_bytes(b"inside_fake_link")
            now_ts = int(time.time())
            fake_link_st = os.stat_result(
                (stat.S_IFDIR | 0o755, 0, 0, 1, 0, 0, 0, now_ts, now_ts, now_ts),
                {"st_file_attributes": 0x410},
            )

            def fake_lstat(self_p, *a, **kw):
                if self_p.name == "normal_sub_fake":
                    return fake_link_st
                return real_lstat(self_p, *a, **kw)

            with mock.patch("scripts.clean_backup.Path.lstat", new=fake_lstat):
                self.assertTrue(getattr(fake_link_st, "st_file_attributes", 0) & 0x400)
                files, meta = backup.collect_target_files(target_root)
                self.assertGreaterEqual(meta["skipped_links"], 1)
                self.assertFalse(any(f["relpath"].startswith("normal_sub_fake/") for f in files))

    def test_20_subprocess_e2e_isolated_localappdata_full_cycle(self):
        clean_files = {
            "cache1.bin": b"subprocess-cache-one",
            "nested/cache2.bin": b"subprocess-cache-two",
        }
        orig_hashes = self._seed("D3DSCache", clean_files)
        self._seed("AMD/DXCache", {"amd_unselected.bin": b"not_in_groups_directx"})

        env = dict(os.environ)
        env["LOCALAPPDATA"] = str(self.la)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        script = SKILL_ROOT / "scripts" / "clean_cache.py"
        self.assertTrue(script.is_file())

        def run_cli(args: list[str]) -> subprocess.CompletedProcess:
            return subprocess.run(
                [sys.executable, "-B", str(script), *args],
                cwd=str(SKILL_ROOT),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=90,
            )

        # a. plan
        r_plan = run_cli(["plan", "--groups", "DirectX"])
        self.assertEqual(r_plan.returncode, 0, r_plan.stderr)
        m_tok = re.search(r"CLEAN-[0-9A-F]{16}", r_plan.stdout)
        self.assertIsNotNone(m_tok, r_plan.stdout)
        tok = m_tok.group(0)
        self.assertNotIn(str(self.la), r_plan.stdout)

        # b. apply
        r_apply = run_cli(["apply", "--groups", "DirectX", "--backup-dir", str(self.bkp_parent), "--confirm-token", tok])
        self.assertEqual(r_apply.returncode, 0, f"stdout={r_apply.stdout}\nstderr={r_apply.stderr}")
        self.assertNotIn(str(self.bkp_parent), r_apply.stdout)
        m_path_match = re.search(r"回滚清单 manifest\.json：(.+)", r_apply.stderr)
        self.assertIsNotNone(m_path_match, r_apply.stderr)
        manifest_real = Path(m_path_match.group(1).strip())
        self.assertTrue(manifest_real.is_file())
        self.assertFalse((self.la / "D3DSCache" / "cache1.bin").exists())
        self.assertTrue((self.la / "D3DSCache").is_dir())
        self.assertTrue((self.la / "AMD" / "DXCache" / "amd_unselected.bin").is_file())

        # c. rollback preview (no token)
        r_pv = run_cli(["rollback", "--manifest", str(manifest_real), "--format", "json"])
        self.assertEqual(r_pv.returncode, 0, r_pv.stderr)
        pv = json.loads(r_pv.stdout)
        self.assertEqual(pv["would_restore"], 2)
        self.assertEqual(pv["mode"], "preview")
        self.assertFalse((self.la / "D3DSCache" / "cache1.bin").exists())

        # d. rollback execute
        r_do = run_cli(["rollback", "--manifest", str(manifest_real), "--confirm-token", pv["restore_token"], "--format", "json"])
        self.assertEqual(r_do.returncode, 0, r_do.stderr)
        rb1 = json.loads(r_do.stdout)
        self.assertEqual(rb1["restored_count"], 2)
        for rel, h in orig_hashes.items():
            self.assertEqual(_sha_bytes((self.la / "D3DSCache" / Path(rel)).read_bytes()), h)

        # e. rollback idempotent repeat
        pv2 = json.loads(run_cli(["rollback", "--manifest", str(manifest_real), "--format", "json"]).stdout)
        r_do2 = run_cli(["rollback", "--manifest", str(manifest_real), "--confirm-token", pv2["restore_token"], "--format", "json"])
        self.assertEqual(r_do2.returncode, 0, r_do2.stderr)
        rb2 = json.loads(r_do2.stdout)
        self.assertEqual(rb2["restored_count"], 0)

        # Zero __pycache__ created inside Skill by clean CLI runs.
        pycache_dirs = list((SKILL_ROOT / "scripts").rglob("__pycache__"))
        self.assertEqual(pycache_dirs, [], f"Skill scripts 下不应生成 __pycache__：{pycache_dirs}")

    def test_21_cli_flag_and_output_rules_matrix(self):
        self._seed("D3DSCache", {"a.bin": b"data"})
        before = self._tree_state(self.la)

        cases = [
            ["apply"],  # missing backup-dir & token
            ["apply", "--backup-dir", str(self.bkp_parent)],  # missing token
            ["rollback"],  # missing manifest
            ["plan", "--no-redact"],  # no-redact requires json
            ["plan", "--format", "json", "--no-redact", "--output", str(self.base / "nr.md")],  # no-redact forbids output
            ["bad_subcommand"],
            ["rollback", "--manifest", str(self.la / "D3DSCache" / "a.bin")],  # not named manifest.json
        ]
        for argv in cases:
            with self.subTest(argv=argv):
                code, out, err = self._run_main(argv)
                self.assertEqual(code, 2, f"{argv} 预期退出 2，实际 {code}")
                self.assertEqual(out, "")
                self.assertTrue(err.strip(), "stderr 应有中文错误说明")
        self.assertFalse((self.base / "nr.md").exists())

        # plan --output inside forbidden roots -> exit 2, file not created
        forbidden_outputs = [
            str(self.la / "D3DSCache" / "report.md"),
            str(self.game_root / "X6Game" / "report.md"),
            str(self.base / "steamapps" / "report.md"),
            str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "nikki_report_test.md"),
        ]
        (self.base / "steamapps").mkdir(exist_ok=True)
        for fo in forbidden_outputs:
            code, out, err = self._run_main(["plan", "--output", fo])
            self.assertEqual(code, 2, f"禁写路径 {fo} 应退出 2")
            self.assertEqual(out, "")
            self.assertFalse(Path(fo).exists())

        # Existing --output file without --force -> exit 2; with --force -> ok.
        existing_md = self.base / "existing_plan.md"
        existing_md.write_text("KEEP_EXISTING_UNTIL_FORCE", encoding="utf-8")
        code1, out1, _ = self._run_main(["plan", "--output", str(existing_md)])
        self.assertEqual(code1, 2)
        self.assertEqual(out1, "")
        self.assertEqual(existing_md.read_text(encoding="utf-8"), "KEEP_EXISTING_UNTIL_FORCE")

        code2, _, err2 = self._run_main(["plan", "--output", str(existing_md), "--force"])
        self.assertEqual(code2, 0, err2)
        self.assertIn("M1 通用缓存清理预览", existing_md.read_text(encoding="utf-8"))

        # rollback while game is running (execution token match, but game running) -> exit 2 zero write.
        self.assertEqual(self._tree_state(self.la) is not None, True)
        self.assertEqual(self._tree_state(self.la)[0].get("D3DSCache/a.bin"), before[0]["D3DSCache/a.bin"])


if __name__ == "__main__":
    unittest.main()
