"""Unit tests for read-only shader cache scanning (safety and accuracy)."""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT))

from scripts.collect_shader_cache import build_shader_cache_targets, scan_directory_readonly, scan_shader_caches


def snapshot_tree(root: Path) -> dict[str, tuple[int, int, str]]:
    """Return {relative_posix_path: (size, mtime_ns, sha256)} for all regular files."""
    snap: dict[str, tuple[int, int, str]] = {}
    for p in sorted(root.rglob("*")):
        if p.is_symlink():
            continue
        if p.is_file():
            data = p.read_bytes()
            st = p.stat()
            snap[p.relative_to(root).as_posix()] = (len(data), st.st_mtime_ns, hashlib.sha256(data).hexdigest())
    return snap


class TestShaderCacheScan(unittest.TestCase):
    def test_scan_normal_nested_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "D3DSCache"
            (root / "sub1" / "deep").mkdir(parents=True)
            (root / "sub2").mkdir(parents=True)
            (root / "a.bin").write_bytes(b"1234")
            (root / "sub1" / "b.bin").write_bytes(b"123456")
            (root / "sub1" / "deep" / "c.bin").write_bytes(b"")

            res = scan_directory_readonly(root)
            self.assertTrue(res["exists"])
            self.assertEqual(res["file_count"], 3)
            self.assertEqual(res["total_bytes"], 10)
            self.assertEqual(res["status"], "ok")
            self.assertIsNotNone(res["latest_mtime_utc"])
            self.assertFalse(res["truncated"])

    def test_not_found_targets_reported_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            items = scan_shader_caches(local_appdata=tmp, steam_libraries=[])
            # Every base catalog entry must be listed even when the directory is missing.
            expected = build_shader_cache_targets(tmp, [], program_data=None)
            self.assertEqual(len(items), len(expected))
            self.assertGreaterEqual(len(items), 7)
            self.assertTrue(all(not i["exists"] and i["status"] == "not_found" for i in items))
            self.assertTrue(all(i["total_bytes"] == 0 and i["total_mb"] == 0 for i in items))
            # M4/T10: only LOCALAPPDATA shader caches are cleanable; platform/engine caches are LIST-only.
            cleanable = {i["name"] for i in items if i.get("cleanable")}
            self.assertIn("NVIDIA OpenGL 着色器缓存 (GLCache)", cleanable)
            self.assertIn("AMD OpenGL 着色器缓存 (GLCache)", cleanable)
            self.assertFalse(any(i.get("cleanable") for i in items if i["vendor_group"] == "UnrealEngine"))

    def test_program_data_target_added_only_when_supplied(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as pd:
            without = build_shader_cache_targets(tmp, [], program_data=None)
            with_pd = build_shader_cache_targets(tmp, [], program_data=pd)
            self.assertEqual(len(with_pd), len(without) + 1)
            nv = [t for t in with_pd if t["name"] == "NVIDIA 磁盘着色器缓存 (NV_Cache)"]
            self.assertEqual(len(nv), 1)
            self.assertIn("NV_Cache", nv[0]["path"])
            self.assertFalse(nv[0]["cleanable"])

    def test_scan_shader_caches_with_steam_library(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            la = base / "LocalAppData"
            lib = base / "SteamLib"
            (la / "NVIDIA" / "DXCache").mkdir(parents=True)
            (la / "NVIDIA" / "DXCache" / "n1.bin").write_bytes(b"12345")
            (lib / "steamapps" / "shadercache" / "1000").mkdir(parents=True)
            (lib / "steamapps" / "shadercache" / "1000" / "s1.bin").write_bytes(b"1234567")

            items = scan_shader_caches(str(la), steam_libraries=[str(lib)])
            self.assertEqual(len(items), len(build_shader_cache_targets(str(la), [str(lib)])))
            nv = next(i for i in items if i["vendor_group"] == "NVIDIA" and i["name"].startswith("NVIDIA DirectX"))
            st = next(i for i in items if i["vendor_group"] == "Steam")
            self.assertEqual(nv["total_bytes"], 5)
            self.assertEqual(st["total_bytes"], 7)
            self.assertEqual(st["steam_lib_index"], 1)

    def test_symlink_and_reparse_not_followed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cache = base / "cache"
            outside = base / "outside_important"
            cache.mkdir()
            outside.mkdir()
            (outside / "big.bin").write_bytes(b"X" * 99999)

            link = cache / "link_to_outside"
            try:
                os.symlink(str(outside), str(link), target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"当前环境不允许创建符号链接（WinError/errno={exc.errno}），由 mock 测试覆盖分支")

            res = scan_directory_readonly(cache)
            self.assertEqual(res["file_count"], 0)
            self.assertEqual(res["total_bytes"], 0)
            self.assertGreaterEqual(res["skipped_links"], 1)
            self.assertTrue((outside / "big.bin").exists())

    def test_root_symlink_guard_branch_via_mock(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "cache"
            root.mkdir()
            (root / "f.bin").write_bytes(b"abc")
            with mock.patch.object(Path, "is_symlink", return_value=True):
                res = scan_directory_readonly(root)
            self.assertEqual(res["status"], "skipped_link")
            self.assertEqual(res["file_count"], 0)

    def test_permission_error_and_truncation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(10):
                (root / f"f{i}.bin").write_bytes(b"abcd")

            trunc = scan_directory_readonly(root, max_entries=2)
            self.assertTrue(trunc["truncated"])
            self.assertEqual(trunc["status"], "truncated")
            self.assertEqual(trunc["file_count"], 2)

            denied = root / "denied_dir"
            denied.mkdir()
            (denied / "d.bin").write_bytes(b"zzzzzz")
            (denied / "d2.bin").write_bytes(b"zzzzzz")

            real_scandir = os.scandir

            def fake_scandir(path):
                if Path(path).name == "denied_dir":
                    raise PermissionError("synthetic access denied")
                return real_scandir(path)

            with mock.patch("scripts.collect_shader_cache.os.scandir", side_effect=fake_scandir):
                res = scan_directory_readonly(root)
            self.assertEqual(res["status"], "partial")
            self.assertGreaterEqual(res["errors_count"], 1)
            # 10 top-level files still counted, 2 inside denied dir not counted.
            self.assertEqual(res["file_count"], 10)

    def test_source_bytes_and_mtime_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            la = Path(tmp) / "LocalAppData"
            (la / "D3DSCache" / "sub").mkdir(parents=True)
            (la / "NVIDIA" / "DXCache").mkdir(parents=True)
            (la / "AMD" / "DXCache").mkdir(parents=True)
            (la / "D3DSCache" / "sub" / "dx.bin").write_bytes(b"directx-cache-data" * 100)
            (la / "NVIDIA" / "DXCache" / "nv.bin").write_bytes(b"nvidia-cache-data" * 100)
            (la / "AMD" / "DXCache" / "amd.bin").write_bytes(b"amd-cache-data" * 100)

            before = snapshot_tree(la)
            items = scan_shader_caches(str(la), steam_libraries=[])
            after = snapshot_tree(la)

            self.assertEqual(before, after)
            self.assertEqual(sum(i["file_count"] for i in items), 3)
            self.assertGreater(sum(i["total_bytes"] for i in items), 0)

    def test_protected_anticheat_dir_pruned(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "cache"
            (root / "EasyAntiCheat").mkdir(parents=True)
            (root / "EasyAntiCheat" / "secret.dat").write_bytes(b"DO_NOT_READ")
            (root / "normal").mkdir()
            (root / "normal" / "ok.bin").write_bytes(b"ok")

            res = scan_directory_readonly(root)
            self.assertEqual(res["file_count"], 1)
            self.assertEqual(res["total_bytes"], 2)
            self.assertGreaterEqual(res["skipped_protected"], 1)


if __name__ == "__main__":
    unittest.main()
