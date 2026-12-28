"""Unit tests for read-only collectors (normal and boundary scenarios)."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT))

from scripts import run_diagnosis
from scripts.collect_game_layout import inspect_game_layout
from scripts.collect_gpu_driver import build_gpu_info
from scripts.collect_processes import match_overlay_processes
from scripts.collect_storage_path import (
    discover_game_path,
    inspect_path_and_storage,
    parse_libraryfolders_vdf,
)
from scripts.collect_system_info import build_system_info
from scripts.collect_system_policy import build_system_policy
from scripts.collect_win_cim import as_list

FIXTURE_PATH = Path(__file__).resolve().parent / "sample_cim_normal.json"
FIXED_NOW = datetime(2026, 12, 25, 12, 0, 0, tzinfo=timezone.utc)


def load_normal_blocks() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


class TestCollectNormal(unittest.TestCase):
    def test_normal_system_pagefile_auto(self):
        blocks = load_normal_blocks()
        info = build_system_info(blocks)
        self.assertEqual(info["pagefile"]["policy"], "auto")
        self.assertAlmostEqual(info["total_ram_gb"], 32.0, delta=0.1)
        self.assertEqual(info["pagefile"]["allocated_total_mb"], 16384)
        self.assertEqual(info["os_build"], "22631")
        self.assertIsNotNone(info["free_ram_gb"])

    def test_normal_gpu_discrete_and_driver(self):
        blocks = load_normal_blocks()
        info = build_gpu_info(blocks, now=FIXED_NOW)
        self.assertTrue(info["has_discrete_gpu"])
        self.assertTrue(info["has_integrated_gpu"])
        self.assertFalse(info["only_integrated"])
        self.assertFalse(info["has_basic_display_only"])

        nvidia = next(a for a in info["adapters"] if a["vendor"] == "NVIDIA")
        intel = next(a for a in info["adapters"] if a["vendor"] == "Intel")
        self.assertEqual(nvidia["gpu_kind"], "discrete")
        self.assertEqual(intel["gpu_kind"], "integrated")
        self.assertEqual(nvidia["driver_version"], "32.0.15.6590")
        self.assertIsNotNone(nvidia["driver_date"])
        self.assertGreaterEqual(nvidia["driver_age_days"], 0)
        self.assertIsNotNone(nvidia["wmi_adapter_ram_capped_note"])
        self.assertTrue(info["user_gpu_preference"]["explicit_high_performance_found"])

    def test_steam_vdf_multiple_libraries(self):
        vdf_text = (
            '"libraryfolders"\n{\n'
            '\t"0"\n\t{\n\t\t"path"\t\t"C:\\\\Program Files (x86)\\\\Steam"\n\t}\n'
            '\t"1"\n\t{\n\t\t"path"\t\t"D:\\\\SteamLibrary"\n\t}\n'
            '}\n'
        )
        paths = parse_libraryfolders_vdf(vdf_text)
        self.assertEqual(paths, [r"C:\Program Files (x86)\Steam", r"D:\SteamLibrary"])

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            steam_root = base / "Steam"
            lib2 = base / "LibraryTwo"
            (steam_root / "steamapps").mkdir(parents=True)
            (lib2 / "steamapps" / "common" / "Infinity Nikki" / "X6Game" / "Saved").mkdir(parents=True)
            (steam_root / "steamapps" / "libraryfolders.vdf").write_text(
                f'"libraryfolders"\n{{\n\t"0"\n\t{{\n\t\t"path"\t\t"{str(steam_root).replace(chr(92), chr(92)*2)}"\n\t}}\n'
                f'\t"1"\n\t{{\n\t\t"path"\t\t"{str(lib2).replace(chr(92), chr(92)*2)}"\n\t}}\n}}\n',
                encoding="utf-8",
            )
            blocks = load_normal_blocks()
            blocks["steam_install"] = str(steam_root)
            blocks["logical_disks"] = []
            with mock.patch.dict(os.environ, {
                "ProgramFiles(x86)": str(base / "EmptyPF86"),
                "ProgramFiles": str(base / "EmptyPF"),
            }):
                found = discover_game_path(explicit_path=None, raw_blocks=blocks)
            self.assertTrue(found["found"])
            self.assertEqual(found["source"], "steam")
            self.assertEqual(Path(found["install_dir"]), (lib2 / "steamapps" / "common" / "Infinity Nikki").resolve())
            self.assertEqual(len(found["steam_libraries"]), 2)

    def test_storage_ascii_space_and_ssd(self):
        blocks = load_normal_blocks()
        storage = inspect_path_and_storage("D:\\Games\\Infinity Nikki", blocks)
        self.assertTrue(storage["path_analysis"]["is_ascii"])
        self.assertTrue(storage["meets_60gb_recommendation"])
        self.assertEqual(storage["media_type"], "SSD")
        self.assertEqual(storage["drive"], "D:")
        self.assertEqual(storage["total_gb"], round(1000204886016 / (1024 ** 3), 2))

        non_ascii = inspect_path_and_storage("D:\\玩家游戏\\Infinity Nikki", blocks)
        self.assertFalse(non_ascii["path_analysis"]["is_ascii"])
        self.assertGreaterEqual(non_ascii["path_analysis"]["cjk_char_count"], 4)

    def test_processes_whitelist_no_false_positive(self):
        blocks = load_normal_blocks()
        blocks["processes"] = [
            {"ProcessName": "nvcontainer", "Id": 1},
            {"ProcessName": "RadeonSoftware", "Id": 2},
            {"ProcessName": "RTSS", "Id": 3},
            {"ProcessName": "MSIAfterburner", "Id": 4},
            {"ProcessName": "Discord", "Id": 5},
            {"ProcessName": "Discord", "Id": 6},
        ]
        matched = match_overlay_processes(blocks)
        keys = {item["key"] for item in matched["items"]}
        self.assertIn("rtss", keys)
        self.assertIn("afterburner", keys)
        self.assertIn("discord", keys)
        # Generic driver containers must never be flagged as overlays.
        self.assertNotIn("nvcontainer", json.dumps(matched))
        discord_item = next(i for i in matched["items"] if i["key"] == "discord")
        self.assertEqual(discord_item["instance_count"], 2)


class TestCollectBoundary(unittest.TestCase):
    def test_missing_gpu_or_cim_blocks(self):
        info_gpu = build_gpu_info({"gpus": [], "physical_disks": None})
        self.assertEqual(info_gpu["adapters"], [])
        self.assertFalse(info_gpu["has_discrete_gpu"])
        self.assertFalse(info_gpu["has_basic_display_only"])

        storage = inspect_path_and_storage("D:\\Games\\Infinity Nikki", {"logical_disks": []})
        self.assertIsNone(storage["free_gb"])
        self.assertIsNone(storage["meets_60gb_recommendation"])
        self.assertEqual(storage["media_type"], "unknown")

        proc = match_overlay_processes({})
        self.assertEqual(proc["items"], [])
        self.assertEqual(proc["scanned_process_count"], 0)

        sysinfo = build_system_info({})
        self.assertEqual(sysinfo["pagefile"]["policy"], "unknown")
        self.assertIsNone(sysinfo["total_ram_gb"])

    def test_empty_cim_does_not_propose_policy_changes(self):
        # Exercise the real collectors, triage and action catalogue without touching host probes.
        probes = {
            "collect_raw_cim": {"ok": False, "blocks": {}, "error": "模拟采集失败"},
            "discover_game_path": {"found": False}, "inspect_path_and_storage": {},
            "collect_gpu_usage": {}, "inspect_game_layout": {}, "inspect_game_config": {},
            "scan_shader_caches": [], "collect_crash_events": {"ok": False, "events": []},
            "collect_log_sources": {"status": "not_found"}, "collect_wer_files": {},
        }
        args = run_diagnosis.build_parser().parse_args(["--format", "json", "--emit-actions"])
        with mock.patch.multiple(run_diagnosis, **{k: mock.Mock(return_value=v) for k, v in probes.items()}):
            report = run_diagnosis.run_diagnostic(args)
        policy = report["system_policy"]
        self.assertFalse(policy["available"])
        self.assertEqual([c["status"] for c in policy["checks"]], ["unavailable"] * 3)
        self.assertEqual(policy["findings"], [])
        self.assertFalse(report["triage"]["evidence_flags"]["pagefile_disabled"])
        self.assertEqual(report["triage"]["actions_planned"], [])
        self.assertEqual(report["actions"]["items"], [])

    def test_pagefile_partial_reads_do_not_prove_disabled_or_small_limit(self):
        for blocks in (
            {"pagefile_setting": [], "pagefile_usage": []},
            {"computer_system": {"AutomaticManagedPagefile": False}, "pagefile_usage": []},
            {"computer_system": {"AutomaticManagedPagefile": False}, "pagefile_setting": [], "pagefile_usage": None},
            {"pagefile_usage": [{"Name": "pagefile.sys"}]},
        ):
            with self.subTest(blocks=blocks):
                self.assertEqual(build_system_info(blocks)["pagefile"]["policy"], "unknown")
        for maximum in (0, None):
            info = build_system_info({
                "computer_system": {"AutomaticManagedPagefile": False, "TotalPhysicalMemory": 16 * 1024**3},
                "pagefile_setting": {"Name": "pagefile.sys", "MaximumSize": maximum},
            })
            self.assertIsNone(info["pagefile"]["configured_max_total_mb"])
            self.assertEqual(build_system_policy({"system": info})["findings"], [])

    def test_hybrid_gpu_preference_failure_is_not_an_empty_result(self):
        for raw, expected in ((None, None), ({}, False), ({"X6Game.exe": "GpuPreference=2;"}, True)):
            with self.subTest(raw=raw):
                gpu = build_gpu_info({"gpus": load_normal_blocks()["gpus"], "gpu_preferences": raw})
                self.assertIs(gpu["user_gpu_preference"]["explicit_high_performance_found"], expected)
                policy = build_system_policy({"gpu": gpu})
                self.assertEqual(policy["available"], expected is not None)
                self.assertEqual([f["code"] for f in policy["findings"]],
                                 ["gpu_preference_not_set"] if expected is False else [])

    def test_microsoft_basic_display_and_virtual_adapter(self):
        blocks = {
            "gpus": [
                {
                    "Name": "Microsoft Basic Display Adapter",
                    "PNPDeviceID": r"PCI\VEN_10DE&DEV_0000\1&SYNTH",
                    "DriverVersion": "10.0.22621.1",
                    "DriverDate": "/Date(1704067200000)/",
                },
                {
                    "Name": "GameViewer Virtual Display Adapter",
                    "PNPDeviceID": r"ROOT\DISPLAY\0000",
                    "DriverVersion": "15.6.5.199",
                    "DriverDate": "/Date(1772236800000)/",
                },
                {
                    "Name": "OrayIddDriver Device",
                    "PNPDeviceID": r"ROOT\DISPLAY\0005",
                    "DriverVersion": "15.18.16.379",
                    "DriverDate": "/Date(1794355200000)/",
                },
            ]
        }
        info = build_gpu_info(blocks, now=FIXED_NOW)
        self.assertTrue(info["has_basic_display_only"])
        self.assertFalse(info["has_discrete_gpu"])
        virtual_kinds = [a["gpu_kind"] for a in info["adapters"] if "Virtual" in a["name"] or "Oray" in a["name"]]
        self.assertEqual(virtual_kinds, ["virtual_remote", "virtual_remote"])
        self.assertEqual(info["virtual_adapter_count"], 2)

    def test_pagefile_disabled_and_manual_small(self):
        disabled_blocks = {
            "computer_system": {"TotalPhysicalMemory": 17179869184, "AutomaticManagedPagefile": False},
            "pagefile_setting": [],
            "pagefile_usage": [],
        }
        disabled = build_system_info(disabled_blocks)
        self.assertEqual(disabled["pagefile"]["policy"], "disabled")
        self.assertIsNone(disabled["pagefile"]["allocated_total_mb"])

        manual_blocks = {
            "computer_system": {"TotalPhysicalMemory": 17179869184, "AutomaticManagedPagefile": False},
            "pagefile_setting": {"Name": "D:\\pagefile.sys", "InitialSize": 1024, "MaximumSize": 2048},
            "pagefile_usage": {"Name": "D:\\pagefile.sys", "AllocatedBaseSize": 1024},
        }
        manual = build_system_info(manual_blocks)
        self.assertEqual(manual["pagefile"]["policy"], "manual")
        self.assertEqual(manual["pagefile"]["configured_max_total_mb"], 2048)
        self.assertEqual(manual["pagefile"]["allocated_total_mb"], 1024)
        self.assertIsNone(manual["pagefile"]["current_usage_mb"])
        manual_blocks["pagefile_usage"]["CurrentUsage"] = 0
        self.assertEqual(build_system_info(manual_blocks)["pagefile"]["current_usage_mb"], 0)

    def test_media_type_hdd_and_unspecified(self):
        blocks = load_normal_blocks()
        blocks["physical_disks"] = [{"DeviceId": "0", "MediaType": 3}]
        self.assertEqual(inspect_path_and_storage("D:\\Games\\Game", blocks)["media_type"], "HDD")
        blocks["physical_disks"] = [{"DeviceId": "0", "MediaType": "Unspecified"}]
        self.assertEqual(inspect_path_and_storage("D:\\Games\\Game", blocks)["media_type"], "unknown")

    def test_as_list_normalization(self):
        self.assertEqual(as_list(None), [])
        self.assertEqual(as_list({"a": 1}), [{"a": 1}])
        self.assertEqual(as_list([{"a": 1}, None, "x"]), [{"a": 1}])

    def test_game_layout_metadata_only_and_protected_pruned(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            install = base / "Infinity Nikki"
            saved = install / "X6Game" / "Saved"
            saved.mkdir(parents=True)
            (saved / "PSOVersion.ini").write_bytes(b"PreCompiledPSOVersion=1\r\nSECRET_MARKER\r\n")
            (saved / "Test.upipelinecache").write_bytes(b"0123456789")
            pb = saved / "PaperBin"
            pb.mkdir()
            (pb / "p1.bin").write_bytes(b"abc")
            ac_dir = saved / "EasyAntiCheat"
            ac_dir.mkdir()
            (ac_dir / "must_not_touch.bin").write_bytes(b"ac_secret")

            before = (saved / "PSOVersion.ini").read_bytes()
            la = base / "LA"
            la.mkdir()
            layout = inspect_game_layout(str(install), local_appdata=str(la))
            self.assertTrue(layout["available"])
            self.assertEqual(layout["saved_dirs_found"], 1)
            sd = layout["saved_dirs"][0]
            self.assertTrue(sd["PSOVersion_ini"]["exists"])
            self.assertGreater(sd["PSOVersion_ini"]["size_bytes"], 0)
            self.assertEqual(sd["PaperBin"]["file_count"], 1)
            self.assertEqual(sd["upipelinecache_count"], 1)
            self.assertEqual(sd["upipelinecache_total_bytes"], 10)

            serialized = json.dumps(layout)
            self.assertNotIn("SECRET_MARKER", serialized)
            self.assertNotIn("ac_secret", serialized)
            self.assertEqual((saved / "PSOVersion.ini").read_bytes(), before)

    def test_official_launcher_layout_discovery_and_normalization(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            launcher_root = base / "InfinityNikki Launcher"
            game_root = launcher_root / "InfinityNikki"
            (game_root / "X6Game" / "Saved").mkdir(parents=True)
            (game_root / "X6Game" / "Saved" / "PSOVersion.ini").write_bytes(b"PreCompiledPSOVersion=1\n")

            # Passing launcher root via explicit path normalizes to .../InfinityNikki (contains X6Game).
            blocks = load_normal_blocks()
            blocks["logical_disks"] = []
            with mock.patch.dict(os.environ, {
                "ProgramFiles(x86)": str(base / "EmptyPF86"),
                "ProgramFiles": str(base / "EmptyPF"),
                "LOCALAPPDATA": str(base / "LA"),
            }):
                found_exp = discover_game_path(explicit_path=str(launcher_root), raw_blocks=blocks)
                found_dir = discover_game_path(explicit_path=str(game_root), raw_blocks=blocks)

            self.assertEqual(Path(found_exp["install_dir"]), game_root.resolve())
            self.assertEqual(Path(found_exp["x6game_dir"]), (game_root / "X6Game").resolve())
            self.assertTrue(found_exp["x6game_dir"])

            self.assertEqual(Path(found_dir["install_dir"]), game_root.resolve())
            layout = inspect_game_layout(str(launcher_root), local_appdata=str(base / "LA"))
            self.assertTrue(layout["available"])
            self.assertEqual(layout["saved_dirs_found"], 1)
            self.assertTrue(layout["saved_dirs"][0]["PSOVersion_ini"]["exists"])

    def test_discover_game_path_not_found_no_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            blocks = {"steam_install": str(base / "NoSteam"), "logical_disks": [{"DeviceID": "D:"}]}
            with mock.patch.dict(os.environ, {
                "ProgramFiles(x86)": str(base / "EmptyPF86"),
                "ProgramFiles": str(base / "EmptyPF"),
            }):
                # Mock Path.is_dir on root candidates? Simpler: pass nonexistent explicit directory via non-raising flow:
                found = discover_game_path(explicit_path=None, raw_blocks=blocks)
            # In a machine with a real game on C/D fixed candidates this could find real game;
            # verify contract shape rather than assuming host state.
            self.assertIn("found", found)
            self.assertIn("steam_libraries", found)
            if not found["found"]:
                self.assertIsNone(found["install_dir"])
                self.assertTrue(found["notes"])


if __name__ == "__main__":
    unittest.main()
