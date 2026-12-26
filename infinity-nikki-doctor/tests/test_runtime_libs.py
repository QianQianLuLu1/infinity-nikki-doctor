"""Tests for read-only runtime in-place detection (M3/T1)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from scripts.collect_runtime_libs import (
    SYSTEM_DLLS,
    build_runtime_report,
    dotnet_version_from_release,
)
from scripts.collect_win_cim import _PS_SCRIPT, run_powershell_script
from scripts.actions_catalog import build_actions


def _full_blocks(release: int = 533320) -> dict:
    return {
        "vc_runtimes": {
            "x64": {"Installed": 1, "Version": "v14.40.33810.00", "Major": 14, "Minor": 40, "Bld": 33810, "Rbld": 0},
            "x86": {"Installed": 1, "Version": "v14.40.33810.00", "Major": 14, "Minor": 40, "Bld": 33810, "Rbld": 0},
        },
        "dotnet_release": {"Release": release, "Version": "4.8.9037.0"},
    }


def _make_system_root(tmp: Path, skip: tuple[str, ...] = ()) -> Path:
    for _, dirname in (("x64", "System32"), ("x86", "SysWOW64")):
        d = tmp / dirname
        d.mkdir(parents=True, exist_ok=True)
        for name, _ in SYSTEM_DLLS:
            if name in skip:
                continue
            (d / name).write_bytes(b"MZ")
    return tmp


class TestDotnetMapping(unittest.TestCase):
    def test_known_release_thresholds(self):
        self.assertEqual(dotnet_version_from_release(533320), "4.8.1")
        self.assertEqual(dotnet_version_from_release(528040), "4.8")
        self.assertEqual(dotnet_version_from_release(461808), "4.7.2")
        self.assertEqual(dotnet_version_from_release(378389), "4.5")

    def test_below_minimum_and_invalid(self):
        self.assertIsNone(dotnet_version_from_release(378388))
        self.assertIsNone(dotnet_version_from_release(None))
        self.assertIsNone(dotnet_version_from_release(True))
        self.assertIsNone(dotnet_version_from_release(-5))


class TestRuntimeReportNormal(unittest.TestCase):
    def test_all_installed_and_dlls_present(self):
        with tempfile.TemporaryDirectory() as td:
            root = _make_system_root(Path(td))
            rep = build_runtime_report(_full_blocks(), system_root=root)
        self.assertTrue(rep["available"])
        self.assertEqual(rep["status"], "ok")
        self.assertTrue(rep["vc_runtime"]["x64"]["installed"])
        self.assertEqual(rep["vc_runtime"]["x64"]["version"], "v14.40.33810.00")
        self.assertEqual(rep["dotnet"]["version"], "4.8.1")
        self.assertEqual(rep["missing_critical"], [])
        self.assertEqual(len(rep["system_dlls"]), len(SYSTEM_DLLS) * 2)

    def test_list_shaped_registry_payload_is_accepted(self):
        blocks = {
            "vc_runtimes": [{"arch": "x64", "Installed": 1, "Version": "v14.38.1.0"}],
            "dotnet_release": [{"Release": 528040}],
        }
        rep = build_runtime_report(blocks, system_root=Path(tempfile.gettempdir()) / "definitely-missing-root")
        self.assertTrue(rep["vc_runtime"]["x64"]["installed"])
        self.assertEqual(rep["vc_runtime"]["x86"]["status"], "unknown")
        self.assertEqual(rep["dotnet"]["version"], "4.8")


class TestRuntimeReportBoundaries(unittest.TestCase):
    def test_only_x64_installed(self):
        blocks = {"vc_runtimes": {"x64": {"Installed": 1, "Version": "v14.40.1"}}, "dotnet_release": {"Release": 533320}}
        with tempfile.TemporaryDirectory() as td:
            rep = build_runtime_report(blocks, system_root=_make_system_root(Path(td)))
        self.assertTrue(rep["vc_runtime"]["x64"]["installed"])
        self.assertFalse(rep["vc_runtime"]["x86"]["installed"])
        self.assertEqual(rep["vc_runtime"]["x86"]["status"], "unknown")
        self.assertEqual(rep["status"], "partial")

    def test_installed_zero_marks_not_installed(self):
        blocks = {"vc_runtimes": {"x64": {"Installed": 0}}, "dotnet_release": {"Release": 533320}}
        with tempfile.TemporaryDirectory() as td:
            rep = build_runtime_report(blocks, system_root=_make_system_root(Path(td)))
        self.assertEqual(rep["vc_runtime"]["x64"]["status"], "not_installed")
        self.assertIn("未检测到", rep["vc_runtime"]["x64"]["label"])

    def test_unreadable_installed_is_unknown_and_never_offers_installation(self):
        with tempfile.TemporaryDirectory() as td:
            root = _make_system_root(Path(td))
            for item in [{}, {"Version": "v14.0"}, *({"Installed": value} for value in
                        (None, False, True, "", "n/a", 1.5, -1, 2, {}, []))]:
                with self.subTest(item=item):
                    blocks = _full_blocks()
                    blocks["vc_runtimes"]["x86"] = item
                    rep = build_runtime_report(blocks, system_root=root)
                    self.assertEqual(rep["vc_runtime"]["x86"]["status"], "unknown")
                    self.assertEqual(rep["vc_runtime"]["x64"]["status"], "ok")
                    self.assertEqual(rep["status"], "partial")
                    self.assertEqual(build_actions({"runtime_libs": rep})["items"], [])

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell gateway")
    def test_powershell_preserves_unknown_and_checks_alternate_registry_view(self):
        # Use the exact probe with a fixture function, without touching the real registry.
        block = _PS_SCRIPT.split("Invoke-Block 'vc_runtimes' {", 1)[1].split("Invoke-Block 'dotnet_release'", 1)[0]
        self.assertIn("Get-ItemProperty -Path $p -ErrorAction Stop", block)
        block = block.replace("Get-ItemProperty -Path $p -ErrorAction Stop", "Get-TestRuntimeRecord $p")
        fixture = r"""
function Get-TestRuntimeRecord([string]$registryPath) {
    if ($registryPath -like '*WOW6432Node*x64') { return @{Installed = 1} }
    if ($registryPath -like '*WOW6432Node*x86') { return @{Installed = 'bad'} }
    return @{Version = 'v14.0'}
}
$answer = & {
"""
        output = run_powershell_script(fixture + block + "ConvertTo-Json -InputObject $answer -Compress")
        self.assertTrue(output["ok"], output.get("error"))
        payload = json.loads(output["stdout"])
        with tempfile.TemporaryDirectory() as td:
            rep = build_runtime_report({"vc_runtimes": payload}, system_root=_make_system_root(Path(td)))
        self.assertEqual(rep["vc_runtime"]["x64"]["status"], "ok")
        self.assertEqual(rep["vc_runtime"]["x86"]["status"], "unknown")


class TestRuntimeReportAbnormal(unittest.TestCase):
    def test_empty_blocks_degrade_without_raising(self):
        rep = build_runtime_report({}, system_root="C:/Windows")
        self.assertFalse(rep["available"])
        self.assertEqual(rep["status"], "unavailable")
        self.assertIn("未执行", rep["reason"])

    def test_missing_dlls_are_reported_per_arch(self):
        with tempfile.TemporaryDirectory() as td:
            root = _make_system_root(Path(td), skip=("d3d12.dll", "xaudio2_9.dll"))
            rep = build_runtime_report(_full_blocks(), system_root=root)
        self.assertEqual(rep["missing_count"], 4)  # 2 dlls x 2 arch dirs
        names = {(m["name"], m["arch"]) for m in rep["missing_critical"]}
        self.assertIn(("d3d12.dll", "x64"), names)
        self.assertIn(("xaudio2_9.dll", "x86"), names)
        self.assertEqual(rep["status"], "partial")
        self.assertTrue(all("不安装" in rep["note"] for _ in (0,)))


if __name__ == "__main__":
    unittest.main()
