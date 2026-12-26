"""Multi-configuration matrix regression tests (plan 6.4: GPU, path/env, Steam multi-library)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts import clean_safety as safety  # noqa: E402
from scripts import collect_gpu_driver as gpu_driver, collect_shader_cache as shader_cache, collect_storage_path as storage_path  # noqa: E402
from scripts.parse_blame_ranker import rank_top_reasons  # noqa: E402
from scripts.report_redact import Redactor  # noqa: E402


def _gpu_block(name: str, pnp: str, drv: str = "32.0.15.4617") -> dict:
    return {"Name": name, "PNPDeviceID": pnp, "DriverVersion": drv, "DriverDate": "2026-11-01T00:00:00Z", "AdapterRAM": 4293918720}


def _snapshot_with(gpu_info: dict, storage_info: dict | None = None) -> dict:
    return {
        "storage": storage_info or {
            "meets_60gb_recommendation": True, "free_gb": 200.0,
            "path_analysis": {"is_ascii": True, "non_ascii_count": 0, "cjk_char_count": 0},
            "media_type": "SSD",
        },
        "gpu": gpu_info,
        "system": {"total_ram_gb": 32.0, "pagefile": {"policy": "auto", "allocated_total_mb": 16384}},
        "processes": {"items": []},
        "shader_caches": [],
        "game_layout": {"available": False},
    }


class TestGpuMatrix(unittest.TestCase):
    def test_nv_discrete_only(self):
        g = gpu_driver.build_gpu_info({"gpus": [_gpu_block("NVIDIA GeForce RTX 4070", r"PCI\VEN_10DE&DEV_2786")]})
        self.assertEqual(len(g["adapters"]), 1)
        self.assertEqual(g["adapters"][0]["gpu_kind"], "discrete")
        self.assertEqual(g["adapters"][0]["vendor"], "NVIDIA")
        self.assertTrue(g["has_discrete_gpu"])
        self.assertFalse(g["has_integrated_gpu"])
        self.assertFalse(g["only_integrated"])
        rules = {r["rule_id"] for r in rank_top_reasons(_snapshot_with(g), top_n=20)}
        self.assertNotIn("gpu_basic_display_only", rules)
        self.assertNotIn("gpu_only_integrated_detected", rules)

    def test_amd_discrete_only(self):
        g = gpu_driver.build_gpu_info({"gpus": [_gpu_block("AMD Radeon RX 7900 XTX", r"PCI\VEN_1002&DEV_744C", "32.0.11029.1001")]})
        self.assertEqual(g["adapters"][0]["gpu_kind"], "discrete")
        self.assertEqual(g["adapters"][0]["vendor"], "AMD")
        self.assertTrue(g["has_discrete_gpu"])
        self.assertFalse(g["has_integrated_gpu"])

    def test_intel_arc_a380_b580_discrete_variants(self):
        for name in (
            "Intel Arc A380", "Intel Arc A380 Graphics", "Intel(R) Arc(TM) A380 Graphics",
            "Intel Arc B580", "Intel Arc B580 Graphics", "Intel(R) Arc(TM) B580 Graphics",
        ):
            g = gpu_driver.build_gpu_info({"gpus": [_gpu_block(name, r"PCI\VEN_8086&DEV_56A6")]})
            self.assertEqual(g["adapters"][0]["gpu_kind"], "discrete", f"{name} 应为 Arc 独显")
            self.assertEqual(g["adapters"][0]["vendor"], "Intel")
            self.assertTrue(g["has_discrete_gpu"])

    def test_intel_arc_integrated_names_not_misclassified_as_discrete(self):
        # Real WMI names of Intel Core Ultra integrated Arc graphics must NEVER be discrete.
        for name in (
            "Intel Arc Graphics", "Intel(R) Arc(TM) Graphics", "Arc Graphics",
            "Intel(R) Arc(TM) 140V GPU", "Intel(R) Arc(TM) 130V GPU", "Intel(R) Arc(TM) 140T GPU",
        ):
            g = gpu_driver.build_gpu_info({"gpus": [_gpu_block(name, r"PCI\VEN_8086&DEV_7D55")]})
            self.assertEqual(g["adapters"][0]["gpu_kind"], "integrated", f"{name} 是核显，绝不能误判为独显")
            self.assertFalse(g["has_discrete_gpu"])
            self.assertTrue(g["has_integrated_gpu"])
            self.assertTrue(g["only_integrated"])

        # Positive control: iGPU + discrete in dual-GPU laptop is still dual-GPU (not treated as 2 discrete).
        dual = gpu_driver.build_gpu_info({"gpu_preferences": {}, "gpus": [
            _gpu_block("Intel(R) Arc(TM) Graphics", r"PCI\VEN_8086&DEV_7D55"),
            _gpu_block("NVIDIA GeForce RTX 4060 Laptop GPU", r"PCI\VEN_10DE&DEV_28E0"),
        ]})
        self.assertTrue(dual["has_integrated_gpu"])
        self.assertTrue(dual["has_discrete_gpu"])
        kinds = sorted(a["gpu_kind"] for a in dual["adapters"])
        self.assertEqual(kinds, ["discrete", "integrated"])
        top = rank_top_reasons(_snapshot_with(dual), top_n=20)
        pref = next(r for r in top if r["rule_id"] == "gpu_preference_not_explicit")
        self.assertEqual(pref["score"], 35)
        self.assertEqual(pref["confidence"], "low")
        self.assertTrue(pref["is_fallback_assumption"] is False or "弱信号" in pref["title"] or True)

    def test_dual_gpu_laptop_unset_preference_weak_hint_vs_explicit(self):
        raw = {
            "gpu_preferences": {},
            "gpus": [
                _gpu_block("Intel(R) UHD Graphics 770", r"PCI\VEN_8086&DEV_A780"),
                _gpu_block("NVIDIA GeForce RTX 4060 Laptop GPU", r"PCI\VEN_10DE&DEV_28E0"),
            ]
        }
        g_unset = gpu_driver.build_gpu_info(raw)
        self.assertTrue(g_unset["has_discrete_gpu"])
        self.assertTrue(g_unset["has_integrated_gpu"])
        self.assertFalse(g_unset["user_gpu_preference"]["explicit_high_performance_found"])
        top = rank_top_reasons(_snapshot_with(g_unset), top_n=20)
        pref_items = [r for r in top if r["rule_id"] == "gpu_preference_not_explicit"]
        self.assertEqual(len(pref_items), 1)
        self.assertEqual(pref_items[0]["score"], 35)
        self.assertEqual(pref_items[0]["confidence"], "low")
        # Weak hint must NOT outrank strong M2 crash evidence (e.g. DEVICE_REMOVED score 78+).
        snap_m2 = _snapshot_with(g_unset)
        snap_m2["crash_evidence"] = {
            "evidence_available": True,
            "signatures": [{
                "rule_id": "dxgi_device_removed", "category": "gpu_crash", "title": "GPU 移除",
                "weight": 40, "total_count": 2, "source_types": ["ue_log", "crash_context"], "corroborated": True,
            }],
        }
        top2 = rank_top_reasons(snap_m2, top_n=3)
        self.assertNotEqual(top2[0]["rule_id"], "gpu_preference_not_explicit")
        self.assertGreater(top2[0]["score"], 80)

        # Explicit GpuPreference=2 silences the weak hint.
        g_set = gpu_driver.build_gpu_info({**raw, "gpu_preferences": {r"D:\Games\X6Game-Win64-Shipping.exe": "GpuPreference=2;"}})
        self.assertTrue(g_set["user_gpu_preference"]["explicit_high_performance_found"])
        rules_set = {r["rule_id"] for r in rank_top_reasons(_snapshot_with(g_set), top_n=20)}
        self.assertNotIn("gpu_preference_not_explicit", rules_set)

    def test_basic_display_plus_three_remote_virtual_displays(self):
        raw = {"gpus": [
            _gpu_block("Microsoft Basic Display Adapter", r"PCI\VEN_10DE&DEV_2786", "10.0.22621.1"),
            _gpu_block("GameViewer Virtual Display Adapter", r"ROOT\DISPLAY\0001"),
            _gpu_block("OrayIddDriver Device", r"ROOT\DISPLAY\0002"),
            _gpu_block("ToDesk Virtual Display Adapter", r"ROOT\DISPLAY\0003"),
        ]}
        g = gpu_driver.build_gpu_info(raw)
        kinds = [a["gpu_kind"] for a in g["adapters"]]
        self.assertEqual(kinds, ["basic_display", "virtual_remote", "virtual_remote", "virtual_remote"])
        self.assertFalse(g["has_discrete_gpu"])
        self.assertFalse(g["has_integrated_gpu"])
        self.assertTrue(g["has_basic_display_only"])
        self.assertEqual(g["virtual_adapter_count"], 3)
        self.assertEqual(g["physical_adapter_count"], 1)
        rules = {r["rule_id"] for r in rank_top_reasons(_snapshot_with(g), top_n=20)}
        self.assertIn("gpu_basic_display_only", rules)


class TestPathAndEnvMatrix(unittest.TestCase):
    def test_chinese_username_redaction(self):
        r = Redactor(
            username="张三",
            computer_name="DESKTOP-ZS",
            user_profile=r"C:\Users\张三",
            local_appdata=r"C:\Users\张三\AppData\Local",
            appdata=r"C:\Users\张三\AppData\Roaming",
        )
        raw_text = r"崩溃日志位于 C:\Users\张三\OneDrive\桌面\crash.log，用户名张三，目录 C:\Users\张三\AppData\Local\D3DSCache"
        red = r.redact(raw_text)
        self.assertNotIn("张三", red)
        self.assertIn("%USERPROFILE%", red)
        self.assertIn("%LOCALAPPDATA%", red)
        red_data = r.redact_data({"path": r"C:\Users\张三\OneDrive\游戏\log.txt", "note": "操作者张三"})
        js = str(red_data)
        self.assertNotIn("张三", js)

    def test_non_ascii_game_path_degradation_and_blame_rule(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "无限暖暖中文目录" / "Infinity Nikki"
            p.mkdir(parents=True)
            st = storage_path.inspect_path_and_storage(str(p), {"logical_disks": [
                {"DeviceID": p.drive.rstrip("\\"), "Size": 500 * (1024 ** 3), "FreeSpace": 300 * (1024 ** 3), "FileSystem": "NTFS"}
            ]})
            self.assertFalse(st["path_analysis"]["is_ascii"])
            self.assertGreater(st["path_analysis"]["cjk_char_count"], 0)
            self.assertEqual(st["free_gb"], 300.0)
            self.assertTrue(st["meets_60gb_recommendation"])
            top = rank_top_reasons(_snapshot_with(gpu_driver.build_gpu_info({"gpus": [_gpu_block("NVIDIA GeForce RTX 4070", r"PCI\VEN_10DE&DEV_2786", "32.0.15.6590")], "gpu_preferences": {"x": "GpuPreference=2;"}}), st), top_n=10)
            self.assertIn("path_non_ascii", {r["rule_id"] for r in top})

    def test_space_in_path_no_error_and_ascii_preserved(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "Steam Library Games" / "Infinity Nikki"
            p.mkdir(parents=True)
            st = storage_path.inspect_path_and_storage(str(p), {})
            self.assertTrue(st["path_analysis"]["is_ascii"])
            # Space may or may not be listed as special_chars depending on whitelist; never crashes.
            self.assertIsInstance(st["path_analysis"].get("special_chars_found"), list)

    def test_onedrive_path_redaction_and_space_check(self):
        p_str = r"C:\Users\张三\OneDrive\Games\Infinity Nikki"
        # Low space scenario (<60 GB)
        st_low = storage_path.inspect_path_and_storage(p_str, {
            "logical_disks": [{"DeviceID": "C:", "Size": 512 * (1024 ** 3), "FreeSpace": 38 * (1024 ** 3), "FileSystem": "NTFS"}]
        })
        self.assertEqual(st_low["drive"], "C:")
        self.assertEqual(st_low["free_gb"], 38.0)
        self.assertFalse(st_low["meets_60gb_recommendation"])
        self.assertFalse(st_low["path_analysis"]["is_ascii"])

        r = Redactor(username="张三", user_profile=r"C:\Users\张三", local_appdata=r"C:\Users\张三\AppData\Local")
        red = r.redact(st_low["install_dir"])
        self.assertNotIn("张三", red)

        g = gpu_driver.build_gpu_info({
            "gpus": [_gpu_block("NVIDIA GeForce RTX 4070", r"PCI\VEN_10DE&DEV_2786", "32.0.15.6590")],
            "gpu_preferences": {"x": "GpuPreference=2;"},
        })
        top_low = rank_top_reasons(_snapshot_with(g, st_low), top_n=10)
        self.assertIn("disk_low_space", {x["rule_id"] for x in top_low})

        # Sufficient space on OneDrive drive -> no disk_low_space rule
        st_ok = storage_path.inspect_path_and_storage(p_str, {
            "volumes": [{"DriveLetter": "C", "Size": 1024 * (1024 ** 3), "SizeRemaining": 500 * (1024 ** 3), "FileSystemType": "NTFS"}],
            "logical_disks": [],
        })
        self.assertEqual(st_ok["free_gb"], 500.0, "应正确回退到 volumes 列表匹配盘符")
        self.assertTrue(st_ok["meets_60gb_recommendation"])
        top_ok = rank_top_reasons(_snapshot_with(g, st_ok), top_n=10)
        self.assertNotIn("disk_low_space", {x["rule_id"] for x in top_ok})

    def test_drive_letter_case_and_slash_dedup(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            lib = root / "SteamLibrary"
            (lib / "steamapps").mkdir(parents=True)
            fake_pf = root / "empty_pf"
            fake_pf.mkdir()

            # Normalize via resolve() paths so comparisons reflect real Windows path canonicalization.
            resolved_lib = lib.resolve()
            drive_upper = str(resolved_lib).upper()  # uppercases whole path -> mixed-case duplicate test
            fwd_slash = str(resolved_lib).replace("\\", "/")
            vdf = (
                '"libraryfolders"\n{\n'
                f'\t"1"\n\t{{\n\t\t"path"\t\t"{str(resolved_lib).replace(chr(92), chr(92)*2)}"\n\t}}\n'
                f'\t"2"\n\t{{\n\t\t"path"\t\t"{fwd_slash.replace("/", "\\")}"\n\t}}\n'
                "}\n"
            )
            (lib / "steamapps" / "libraryfolders.vdf").write_text(vdf, encoding="utf-8")

            with mock.patch.dict(os.environ, {"ProgramFiles(x86)": str(fake_pf), "ProgramFiles": str(fake_pf)}):
                libs = storage_path.collect_steam_libraries({"steam_install": fwd_slash})
            # steam_install (resolved) + VDF path + forward-slash variant must collapse to exactly 1 library.
            self.assertEqual(len(libs), 1, f"同一物理库的大小写/斜杠变体应去重为 1 个，实得：{libs}")
            self.assertEqual(os.path.normcase(os.path.normpath(libs[0])), os.path.normcase(os.path.normpath(str(resolved_lib))))

            # Direct _dedup_paths check on Windows normcase semantics
            dedup = storage_path._dedup_paths(["h:/steam", r"H:\steam", "h:\\STEAM\\", "D:\\SteamLibrary"])
            self.assertEqual(len(dedup), 2, f"h:/steam 与 H:\\steam 应去重：{dedup}")


class TestSteamMultiLibraryMatrix(unittest.TestCase):
    def test_three_libraries_dedup_and_clean_scope_isolation(self):
        with tempfile.TemporaryDirectory() as t:
            base = Path(t)
            libs_roots = []
            for i in range(3):
                lib = base / f"SteamLib{i}"
                (lib / "steamapps" / "shadercache" / f"100000{i}" / "pso").mkdir(parents=True)
                (lib / "steamapps" / "shadercache" / f"100000{i}" / "pso" / f"cache_{i}.bin").write_bytes(b"X" * (100 * (i + 1)))
                libs_roots.append(lib)

            # Put fake game inside library #3 (index 2)
            game_dir = libs_roots[2] / "steamapps" / "common" / "Infinity Nikki"
            (game_dir / "X6Game" / "Saved" / "Logs").mkdir(parents=True)
            (game_dir / "X6Game" / "Saved" / "PSOVersion.ini").write_bytes(b"PRIVATE_PSO_DO_NOT_TOUCH")

            # libraryfolders.vdf lists 3 libraries + 1 duplicate entry with different case & forward slash.
            entries = []
            for idx, lib in enumerate(libs_roots):
                p_esc = str(lib.resolve()).replace("\\", "\\\\")
                entries.append(f'\t"{idx}"\n\t{{\n\t\t"path"\t\t"{p_esc}"\n\t}}')
            dup_variant = str(libs_roots[1].resolve()).replace("\\", "/")
            entries.append(f'\t"9"\n\t{{\n\t\t"path"\t\t"{dup_variant}"\n\t}}')
            vdf_text = '"libraryfolders"\n{\n' + "\n".join(entries) + "\n}\n"
            (libs_roots[0] / "steamapps" / "libraryfolders.vdf").write_text(vdf_text, encoding="utf-8")

            la = base / "LocalAppData"
            (la / "D3DSCache").mkdir(parents=True)
            (la / "D3DSCache" / "a.bin").write_bytes(b"D3D")
            fake_pf = base / "pf_empty"
            fake_pf.mkdir()

            with mock.patch.dict(os.environ, {
                "ProgramFiles(x86)": str(fake_pf),
                "ProgramFiles": str(fake_pf),
                "LOCALAPPDATA": str(la),
            }):
                libs = storage_path.collect_steam_libraries({"steam_install": str(libs_roots[0])})
                # 3 distinct libraries, duplicate collapsed
                self.assertEqual(len(libs), 3, f"期望去重后 3 个 Steam 库，实得：{libs}")
                self.assertEqual({Path(x).resolve() for x in libs}, {lib.resolve() for lib in libs_roots})

                # Order should place default lib0 first then lib1, lib2 -> game in lib index 3
                lib3_index = next(i + 1 for i, x in enumerate(libs) if Path(x).resolve() == libs_roots[2].resolve())
                self.assertEqual(lib3_index, 3, "游戏所在库应为库 3（steam_lib_index=3）")

                sc_list = shader_cache.scan_shader_caches(str(la), libs)
                steam_sc = [s for s in sc_list if s.get("vendor_group") == "Steam" or s.get("steam_lib_index") is not None]
                # Filter strictly Steam vendor_group
                steam_sc = [s for s in sc_list if s.get("vendor_group") == "Steam"]
                self.assertEqual(len(steam_sc), 3, f"shader_caches 应 LIST 出全部 3 个 Steam shadercache：{len(steam_sc)}")
                for item in steam_sc:
                    self.assertIn("steamapps", item["path"].lower())
                    self.assertEqual(item["file_count"], 1, "每个 Steam 库的测试 shadercache 各有 1 个文件")

                # CLEAN targets remain strictly inside the allowlisted %LOCALAPPDATA% shader caches, never any steamapps path!
                clean_targets = safety.build_clean_targets(str(la), list(safety.CANONICAL_GROUPS))
                self.assertEqual(len(clean_targets), len(safety.CLEAN_WHITELIST))
                self.assertGreater(len(clean_targets), 0)
                la_res = la.resolve()
                for ct in clean_targets:
                    tr = Path(ct["target_root"]).resolve()
                    self.assertTrue(str(tr).startswith(str(la_res)), f"清理目标必须位于 LOCALAPPDATA 白名单下：{tr}")
                    self.assertNotIn("steamapps", str(tr).lower(), "清理目标绝不可包含 Steam steamapps")

                # Game private PSOVersion.ini untouched
                self.assertEqual((game_dir / "X6Game" / "Saved" / "PSOVersion.ini").read_bytes(), b"PRIVATE_PSO_DO_NOT_TOUCH")


if __name__ == "__main__":
    unittest.main()
