"""M2 parser & read-only collector tests (normal, abnormal/boundary, redline classes)."""

from __future__ import annotations

import ast
import json
import subprocess as _sp
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.collect_log_source_scan import collect_log_sources
from scripts.collect_wer_files import collect_wer_files
from scripts.collect_win_cim import _PS_EVENTS_SCRIPT, collect_crash_events
from scripts.parse_crash_context_parser import parse_crash_contexts, parse_time_of_crash
from scripts.parse_crash_correlator import compare_driver_versions, correlate_evidence
from scripts.parse_event_log_parser import parse_crash_events, parse_event_message
from scripts.parse_signature_rules import map_symptom_hint
from scripts.parse_ue_log_parser import parse_log_timestamp, parse_ue_logs
from scripts.parse_wer_parser import parse_wer_reports, parse_wer_text

SKILL_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = SKILL_ROOT / "tests"
ASSETS = SKILL_ROOT / "assets"
SCRIPTS_DIR = SKILL_ROOT / "scripts"

REDACT_FORBIDDEN_SENTINELS = (
    "SecretUserName99",
    "0123456789abcdef0123456789abcdef",
    "9876543210abcdef9876543210abcdef",
    "SuperSecretToken_ABC123XYZ",
    "player_secret_12345@example.com",
    "OtherBrowserPrivateName",
    "other_private_module",
    "ini_sentinel_NEVER_READ_777",
    "DMP_BINARY_SENTINEL_SHOULD_NEVER_BE_READ",
)


def load_fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


class TestM2PureParsers(unittest.TestCase):
    def test_01_parse_modules_pure_ast_no_io(self) -> None:
        banned_import_roots = {
            "os", "pathlib", "shutil", "subprocess", "io", "ctypes", "cffi", "winreg",
            "socket", "urllib", "http", "tempfile", "glob",
        }
        banned_calls = {"open", "exec", "eval", "compile"}
        banned_attrs = {
            "scandir", "listdir", "walk", "read_text", "read_bytes", "write_text", "write_bytes",
            "stat", "lstat", "mkdir", "unlink", "rmdir", "chmod", "utime", "system", "popen", "kill",
        }
        files = sorted(SCRIPTS_DIR.glob("parse_*.py"))
        self.assertGreaterEqual(len(files), 7)
        for fp in files:
            tree = ast.parse(fp.read_text(encoding="utf-8"), filename=str(fp))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], banned_import_roots, f"{fp.name} imports {alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    mod_root = (node.module or "").split(".")[0]
                    self.assertNotIn(mod_root, banned_import_roots, f"{fp.name} imports from {node.module}")
                elif isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name):
                        self.assertNotIn(node.func.id, banned_calls, f"{fp.name} calls {node.func.id}")
                    elif isinstance(node.func, ast.Attribute):
                        self.assertNotIn(node.func.attr, banned_attrs, f"{fp.name} calls .{node.func.attr}")

    def test_02_ue_log_gpu_crash_and_adapter_driver_vram(self) -> None:
        raw_log = load_fixture_bytes("sample_ue_gpu_crash.log")
        # Simulate split into non-contiguous windows (head 900 bytes + tail 1200 bytes) is separately tested;
        # here pass complete file in head_raw.
        res = parse_ue_logs({
            "status": "ok",
            "logs": [{
                "path": r"H:\InfinityNikki Launcher\InfinityNikki\X6Game\Saved\Logs\X6Game.log",
                "source_kind": "install_saved_logs",
                "mtime_utc": "2026-12-24T19:12:46+00:00",
                "head_raw": raw_log,
                "tail_raw": b"",
                "window_noncontiguous": False,
            }],
            "stats": {"candidate_log_files": 1, "bytes_read": len(raw_log)},
        })
        ad = res["adapter_info"]
        self.assertIsNotNone(ad)
        self.assertEqual(ad["name"], "NVIDIA GeForce RTX 3080")
        self.assertEqual(ad["dedicated_vram_mb"], 10067)  # cures WMI 4GB truncation
        self.assertEqual(ad["driver_version_unified"], "546.17")
        self.assertEqual(ad["driver_version_internal"], "31.0.15.4617")
        self.assertEqual(ad["driver_build_date"], "2023-11-09")
        self.assertEqual(res["engine_version"], "5.4.4")
        self.assertFalse(res["vram_over_subscription"])

        rule_ids = {s["rule_id"] for s in res["signatures"]}
        self.assertIn("dxgi_device_removed", rule_ids)
        self.assertIn("gpu_crashed_d3d_removed_text", rule_ids)
        # Info lines for RayTracing / LogPakFile must NOT trigger error signatures.
        self.assertNotIn("raytracing_error_signature", rule_ids)
        self.assertNotIn("pak_iostore_corruption", rule_ids)

        blob = json.dumps(res, ensure_ascii=False)
        for s in REDACT_FORBIDDEN_SENTINELS:
            self.assertNotIn(s, blob)

    def test_03_ue_log_oom_budget_and_driver_compare(self) -> None:
        raw_log = load_fixture_bytes("sample_ue_oom.log")
        res = parse_ue_logs({
            "status": "ok",
            "logs": [{"path": r"C:\X6Game\Saved\Logs\X6Game.log", "source_kind": "install_saved_logs",
                      "mtime_utc": "2026-12-24T20:07:12+00:00", "head_raw": raw_log, "tail_raw": b"",
                      "window_noncontiguous": False}],
            "stats": {},
        })
        self.assertEqual(res["memory_budget"]["local_used_mb"], 15320.0)
        self.assertEqual(res["memory_budget"]["local_budget_mb"], 14200.0)
        self.assertTrue(res["vram_over_subscription"])
        rule_ids = {s["rule_id"] for s in res["signatures"]}
        self.assertIn("out_of_memory_explicit", rule_ids)
        self.assertNotIn("pak_iostore_corruption", rule_ids)
        self.assertNotIn("pso_creation_failure", rule_ids)

        # Driver compare: last-two-segment rule ignores 31.x vs 32.x first-segment prefix.
        cmp_same = compare_driver_versions("31.0.15.6094", "560.94", "32.0.15.6094")
        self.assertFalse(cmp_same["driver_changed_since_log"])
        cmp_diff = compare_driver_versions("32.0.15.6094", "560.94", "32.0.15.4617")
        self.assertTrue(cmp_diff["driver_changed_since_log"])

    def test_04_ue_log_cache_corrupt_and_timestamps(self) -> None:
        raw_log = load_fixture_bytes("sample_ue_cache_corrupt.log")
        res = parse_ue_logs({
            "status": "ok",
            "logs": [{"path": r"H:\X6Game\Saved\Logs\X6Game.log", "source_kind": "install_saved_logs",
                      "mtime_utc": "2026-12-25T10:31:05+00:00", "head_raw": raw_log, "tail_raw": b"",
                      "window_noncontiguous": False}],
            "stats": {},
        })
        rule_ids = {s["rule_id"] for s in res["signatures"]}
        self.assertTrue({"shader_compile_failure", "pso_creation_failure", "pak_iostore_corruption"}.issubset(rule_ids))
        self.assertNotIn("dxgi_device_removed", rule_ids)
        self.assertNotIn("out_of_memory_explicit", rule_ids)

        # Noncontiguous window decoding: omitted middle marker, both head and tail parsed.
        head = "LogShaderCompilers: Error: Shader compilation failed\n".encode("utf-8") + b"A" * 5000
        tail = b"B" * 5000 + "\nLogWindows: Error: Out of memory\n".encode("utf-8")
        win_res = parse_ue_logs({
            "status": "ok",
            "logs": [{"path": r"D:\big.log", "source_kind": "install_saved_logs",
                      "mtime_utc": "2026-12-25T10:31:05+00:00", "head_raw": head, "tail_raw": tail,
                      "window_noncontiguous": True}],
            "stats": {"truncated_by_budget": False},
        })
        win_rules = {s["rule_id"] for s in win_res["signatures"]}
        self.assertIn("shader_compile_failure", win_rules)
        self.assertIn("out_of_memory_explicit", win_rules)

        ts, est = parse_log_timestamp("[2026.12.24-19.12.45:123][  1]LogD3D12RHI: Error", None)
        self.assertFalse(est)
        self.assertTrue(ts.endswith("+00:00"))
        ts2, est2 = parse_log_timestamp("No timestamp here", "2026-12-24T19:00:00+00:00")
        self.assertTrue(est2)
        self.assertEqual(ts2, "2026-12-24T19:00:00+00:00")

    def test_05_crash_context_allowlist_privacy_xxe_and_time_formats(self) -> None:
        raw_xml = load_fixture_bytes("sample_crash_context.runtime-xml")
        res = parse_crash_contexts(
            [{"path": r"H:\InfinityNikki Launcher\InfinityNikki\X6Game\Saved\Crashes\UECC-Windows-001\CrashContext.runtime-xml",
              "mtime_utc": "2026-12-24T19:12:50+00:00", "xml_raw": raw_xml}],
            [{"path": r"H:\...\UECC-CrashReport.dmp", "size_bytes": 1024 * 1024 * 18, "mtime_utc": "2026-12-24T19:12:51+00:00"}],
        )
        self.assertEqual(res["context_count"], 1)
        ctx = res["contexts"][0]
        self.assertEqual(ctx["crash_type"], "GPUCrash")
        self.assertEqual(ctx["occurred_at_utc"], "2026-12-24T19:12:45+00:00")
        self.assertIn("nvwgf2umx.dll", ctx["top_modules"])
        for mod in ctx["top_modules"]:
            self.assertNotIn("/", mod)
            self.assertNotIn("\\", mod)
        self.assertIn("dxgi_device_removed", ctx["matched_rule_ids"])
        self.assertEqual(res["dumps"]["count"], 1)
        self.assertEqual(res["dumps"]["total_mb"], 18.0)

        blob = json.dumps(res, ensure_ascii=False)
        self.assertNotIn("SecretDir", blob)
        for s in REDACT_FORBIDDEN_SENTINELS:
            self.assertNotIn(s, blob)

        # TimeOfCrash formats: Unix sec, 1601 sec, ISO string, invalid fallback.
        unix_sec = 1798193565  # approx 2026-12-24 19:32:45 UTC
        ts_unix = parse_time_of_crash(str(unix_sec))
        self.assertTrue(ts_unix.startswith("2026-12-"))
        ts_1601 = parse_time_of_crash(str(unix_sec + 11644473600))
        self.assertEqual(ts_unix, ts_1601)
        self.assertEqual(parse_time_of_crash("2026-12-24T19:12:45Z"), "2026-12-24T19:12:45+00:00")
        self.assertEqual(parse_time_of_crash("12345", "fallback"), "fallback")

        # XXE / DOCTYPE rejection (both upper and lower case).
        for bad in (
            b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe "boom_content">]><a><ErrorMessage>&xxe;</ErrorMessage></a>',
            b'<?xml version="1.0"?><!doctype a><a><ErrorMessage>x</ErrorMessage></a>',
        ):
            r_bad = parse_crash_contexts([{"path": "x.runtime-xml", "xml_raw": bad, "mtime_utc": None}], [])
            self.assertEqual(r_bad["rejected_unsafe_xml"], 1)
            self.assertEqual(r_bad["context_count"], 0)
            self.assertNotIn("boom_content", json.dumps(r_bad, ensure_ascii=False))

    def test_06_wer_appcrash_livekernel_and_filters(self) -> None:
        app_raw = load_fixture_bytes("sample_wer_appcrash.wer")
        lk_raw = load_fixture_bytes("sample_wer_livekernel.wer")
        unrelated_text = (
            "Version=1\r\nEventType=APPCRASH\r\nEventTime=134027400000000000\r\n"
            "AppName=OtherBrowserPrivateName.exe\r\n"
            "Sig[0].Value=OtherBrowserPrivateName.exe\r\n"
            "Sig[3].Value=other_private_module.dll\r\n"
            "Sig[6].Value=c0000005\r\n"
        )
        unrelated_raw = b"\xff\xfe" + unrelated_text.encode("utf-16-le")
        ac_text = "Version=1\nEventType=APPCRASH\nAppName=EasyAntiCheat_Setup.exe\nSig[0].Value=EasyAntiCheat_Setup.exe\n"
        ac_raw = b"\xff\xfe" + ac_text.encode("utf-16-le")

        raw_wer = {
            "status": "ok",
            "stats": {"dirs_listed": 10, "permission_denied_count": 1},
            "reports": [
                {"path": r"C:\ProgramData\Microsoft\Windows\WER\ReportArchive\AppCrash_X6Game-Win64-Shipping.exe_x\Report.wer",
                 "dir_name": "AppCrash_X6Game-Win64-Shipping.exe_x", "mtime_utc": "2026-12-24T19:12:47+00:00",
                 "source_label": "WER ReportArchive (系统公共目录)", "raw": app_raw},
                {"path": r"C:\ProgramData\Microsoft\Windows\WER\ReportArchive\LiveKernelEvent_141_y\Report.wer",
                 "dir_name": "LiveKernelEvent_141_y", "mtime_utc": "2026-12-24T19:12:50+00:00",
                 "source_label": "WER ReportArchive (系统公共目录)", "raw": lk_raw},
                {"path": r"C:\ProgramData\Microsoft\Windows\WER\ReportQueue\AppCrash_OtherBrowserPrivateName_z\Report.wer",
                 "dir_name": "AppCrash_OtherBrowserPrivateName_z", "mtime_utc": "2026-12-24T19:00:00+00:00",
                 "source_label": "WER ReportQueue (系统公共目录)", "raw": unrelated_raw},
                {"path": r"C:\ProgramData\Microsoft\Windows\WER\ReportArchive\AppCrash_EasyAntiCheat_w\Report.wer",
                 "dir_name": "AppCrash_EasyAntiCheat_w", "mtime_utc": "2026-12-24T19:01:00+00:00",
                 "source_label": "WER ReportArchive (系统公共目录)", "raw": ac_raw},
            ],
        }
        res = parse_wer_reports(raw_wer)
        self.assertEqual(res["kept_count"], 2)
        self.assertEqual(res["appcrash_count"], 1)
        self.assertEqual(res["livekernel_count"], 1)
        self.assertEqual(res["filtered_unrelated_count"], 2)

        # Newest first: LiveKernelEvent at 19:12:50, APPCRASH at 19:12:47.
        self.assertEqual(res["reports"][0]["event_type"], "LiveKernelEvent")
        self.assertEqual(res["reports"][0]["livekernel_code"], "0x141")
        self.assertEqual(res["reports"][1]["event_type"], "APPCRASH")
        self.assertEqual(res["reports"][1]["fault_module"], "nvwgf2umx.dll")
        self.assertEqual(res["reports"][1]["exception_code"], "0xc0000005")

        rule_ids = {s["rule_id"] for s in res["signatures"]}
        self.assertIn("livekernel_141", rule_ids)
        self.assertIn("gpu_driver_kernel_module", rule_ids)

        blob = json.dumps(res, ensure_ascii=False)
        self.assertNotIn("EasyAntiCheat", blob)
        for s in REDACT_FORBIDDEN_SENTINELS:
            self.assertNotIn(s, blob)

        # Direct parser check: missing Sig fields do not raise; fallback fields used.
        p = parse_wer_text("EventType=APPCRASH\nAppName=X6Game.exe\nModName=kernel32.dll\nExceptionCode=0xc000007b\n")
        self.assertEqual(p["exception_code"], "0xc000007b")
        p2 = parse_wer_text("EventType=APPCRASH\nSig[0].Value=X6Game.exe\nSig[3].Value=amdxc64.dll\nSig[6].Value=c000007b\n")
        self.assertEqual(p2["fault_module"], "amdxc64.dll")
        self.assertEqual(p2["exception_code"], "0xc000007b")

    def test_07_event_log_parser_chinese_english_and_context(self) -> None:
        events = json.loads(load_fixture_bytes("sample_events.json").decode("utf-8"))
        res = parse_crash_events({"ok": True, "events": events, "counts": {"application_error_1000": 3}, "error": None}, days=7)
        self.assertTrue(res["query_ok"])
        self.assertEqual(res["kept_count"], 3)  # app error + livekernel + display 4101
        self.assertEqual(res["kernel_power_41_count"], 1)
        self.assertEqual(res["filtered_unrelated_count"], 2)

        rule_counts = {s["rule_id"]: s["count"] for s in res["signatures"]}
        self.assertEqual(rule_counts.get("display_driver_timeout_4101"), 1)  # no double-count via direct+regex
        self.assertIn("livekernel_141", rule_counts)
        self.assertIn("gpu_driver_kernel_module", rule_counts)
        # Kernel-Power 41 produces NO direct crash signature.
        self.assertFalse(any("kernel_power" in s["rule_id"] for s in res["signatures"]))

        blob = json.dumps(res, ensure_ascii=False)
        for s in REDACT_FORBIDDEN_SENTINELS:
            self.assertNotIn(s, blob)
        self.assertNotIn("EasyAntiCheat", blob)

        # English Event 1000 format
        p_en = parse_event_message({
            "ProviderName": "Application Error",
            "Id": 1000,
            "TimeCreated": "2026-12-24T10:00:00Z",
            "Message": "Faulting application name: X6Game-Win64-Shipping.exe, version: 1.0.0.0, time stamp: 0x67500100\n"
                       "Faulting module name: nvwgf2umx.dll, version: 32.0.15.4617, time stamp: 0x674ff900\n"
                       "Exception code: 0xc0000005",
        })
        self.assertEqual(p_en["app_name"], "X6Game-Win64-Shipping.exe")
        self.assertEqual(p_en["fault_module"], "nvwgf2umx.dll")
        self.assertEqual(p_en["exception_code"], "0xc0000005")

    def test_08_correlator_merges_official_issues_and_privacy(self) -> None:
        ue_res = parse_ue_logs({
            "status": "ok",
            "logs": [{"path": r"H:\InfinityNikki Launcher\InfinityNikki\X6Game\Saved\Logs\X6Game.log",
                      "source_kind": "install_saved_logs", "mtime_utc": "2026-12-24T19:12:45+00:00",
                      "head_raw": load_fixture_bytes("sample_ue_gpu_crash.log"), "tail_raw": b"",
                      "window_noncontiguous": False}],
            "stats": {},
        })
        crc_res = parse_crash_contexts(
            [{"path": r"H:\...\CrashContext.runtime-xml", "mtime_utc": "2026-12-24T19:12:45+00:00",
              "xml_raw": load_fixture_bytes("sample_crash_context.runtime-xml")}], []
        )
        wer_res = parse_wer_reports({"status": "ok", "stats": {}, "reports": [
            {"path": "a.wer", "dir_name": "AppCrash_X6Game-Win64-Shipping.exe_1", "mtime_utc": "2026-12-24T19:12:47+00:00",
             "source_label": "WER", "raw": load_fixture_bytes("sample_wer_appcrash.wer")},
        ]})
        ev_res = parse_crash_events({
            "ok": True,
            "events": [e for e in json.loads(load_fixture_bytes("sample_events.json").decode("utf-8")) if e["Id"] != 41],
            "counts": {},
        }, days=7)

        links = json.loads((ASSETS / "official_links.json").read_text(encoding="utf-8"))
        issues = json.loads((ASSETS / "official_known_issues.json").read_text(encoding="utf-8"))["items"]
        snap = {"gpu": {"adapters": [{"name": "NVIDIA GeForce RTX 3080", "gpu_kind": "discrete", "driver_version": "32.0.15.6094"}]}}

        hint = "更新显卡驱动后开光追进星海地图就 Device Removed，联系手机 10000000000 用户 DemoPlayer42"
        res = correlate_evidence(ue_res, crc_res, wer_res, ev_res, snap, issues, symptom_hint=hint, links=links)

        self.assertTrue(res["evidence_available"])
        self.assertGreaterEqual(res["corroborated_signature_count"], 1)
        self.assertTrue(any(c["cross_source"] for c in res["clusters"]))
        # Driver in log (15.4617) differs from current WMI (15.6094)
        self.assertTrue(res["driver_comparison"]["driver_changed_since_log"])

        hint_tags = {h["tag"] for h in res["symptom_hints_matched"]}
        self.assertTrue({"raytracing", "after_driver_update", "specific_level", "device_removed_text"}.issubset(hint_tags))

        # Official issue match from 1.5 (acknowledged, NOT fixed) via 星海/specific_level
        om_15 = [m for m in res["official_issue_matches"] if m["status"] == "acknowledged_in_statement"]
        self.assertTrue(om_15)
        self.assertTrue(all(m["fixed_in_version"] is None for m in om_15))
        for match in res["official_issue_matches"]:
            self.assertIn("版本", match["guidance"])
            self.assertNotIn("更新至当前最新版本", match["guidance"])
            self.assertNotIn("优先使用官方启动器修复", match["guidance"])
        for m in om_15:
            self.assertNotIn("已修复版本为", m["guidance"])
            self.assertTrue(m["source_url"])

        # Official issue match from 1.0 fixed notes
        res_10 = correlate_evidence({}, {}, {}, {}, {}, issues, symptom_hint="玩停电大抢救任务时闪退", links=links)
        fixed_matches = [m for m in res_10["official_issue_matches"] if m["status"] == "fixed_in_version_notes"]
        self.assertTrue(fixed_matches)
        self.assertEqual(fixed_matches[0]["fixed_in_version"], "1.0")

        blob = json.dumps(res, ensure_ascii=False)
        for s in REDACT_FORBIDDEN_SENTINELS + ("DemoPlayer42", "10000000000", hint, "手机"):
            self.assertNotIn(s, blob)

        # Pure symptom hint map returns no raw string
        self.assertEqual(map_symptom_hint(""), [])
        self.assertEqual(map_symptom_hint(None), [])
        # Non-matching normal text returns []
        self.assertEqual(map_symptom_hint("今天天气不错"), [])


class TestM2CollectorsAndBoundaries(unittest.TestCase):
    def test_09_collect_log_sources_never_reads_ini_or_dmp_window_and_pruning(self) -> None:
        with tempfile.TemporaryDirectory(prefix="nikki_m2_log_test_") as tmp:
            root = Path(tmp)
            inst = root / "GameInstall"
            la = root / "LocalAppData"
            extra = root / "CustomLogs"
            logs_dir = inst / "X6Game" / "Saved" / "Logs"
            logs_dir.mkdir(parents=True)
            extra.mkdir(parents=True)

            # Construct 1 MB log: marker at start, marker at very end, sentinel in middle & separate ini.
            head_text = "LogD3D12RHI: Found D3D12 adapter 0: NVIDIA GeForce RTX 3080\nLogD3D12RHI: Error: GPU Crashed or D3D Device Removed.\nLogD3D12RHI: Error: DXGI_ERROR_DEVICE_REMOVED (0x887A0005)\n"
            tail_text = "LogShaderCompilers: Error: Shader compilation failed\n"
            filler = "x" * 80 + "\n"
            filler_times = int((1024 * 1024) / len(filler))
            big_log = head_text + (filler * filler_times) + tail_text
            log_path = logs_dir / "X6Game.log"
            log_path.write_bytes(big_log.encode("utf-8"))

            # PSOVersion.ini & other ini sentinel files (must NEVER be opened).
            (logs_dir / "PSOVersion.ini").write_bytes(b"ini_sentinel_NEVER_READ_777")
            (logs_dir / "PrivateConfig.ini").write_bytes(b"another_ini_secret_888")
            # A directory named fake.log (not a regular file)
            (logs_dir / "dir_named.log").mkdir()

            # Crash folder with CrashContext, .dmp sentinel, and an anti-cheat sibling crash dir
            crash_dir = inst / "X6Game" / "Saved" / "Crashes" / "UECC-Windows-20261224"
            crash_dir.mkdir(parents=True)
            (crash_dir / "CrashContext.runtime-xml").write_bytes(load_fixture_bytes("sample_crash_context.runtime-xml"))
            dmp_payload = b"DMP_BINARY_SENTINEL_SHOULD_NEVER_BE_READ" + b"\x00" * 1024
            (crash_dir / "UECC-Windows-123.dmp").write_bytes(dmp_payload)
            (crash_dir / "crash_copy.log").write_text("LogWindows: Error: Out of memory\n", encoding="utf-8")

            ac_dir = inst / "X6Game" / "Saved" / "Crashes" / "EasyAntiCheat_CrashFolder"
            ac_dir.mkdir(parents=True)
            (ac_dir / "CrashContext.runtime-xml").write_bytes(b"<CrashContext><ErrorMessage>ini_sentinel_NEVER_READ_777</ErrorMessage></CrashContext>")

            # Custom --log-path folder log
            (extra / "manual_crash.log").write_text("LogWindows: Error: Exception 0xC000007B\n", encoding="utf-8")

            real_open = open
            def guarded_open(file, mode="r", *args, **kwargs):
                name_l = str(file).lower()
                if name_l.endswith(".ini") or name_l.endswith(".dmp"):
                    raise AssertionError(f"Red-line violation: attempted to open protected file {file}")
                if isinstance(mode, str) and any(ch in mode for ch in "wax+"):
                    raise AssertionError(f"Red-line violation: write mode {mode} in collect_log_sources on {file}")
                return real_open(file, mode, *args, **kwargs)

            with mock.patch("builtins.open", side_effect=guarded_open):
                scan = collect_log_sources(
                    install_dir=str(inst),
                    local_appdata=str(la),
                    extra_log_dir=str(extra),
                    max_log_files=10,
                    max_crash_dirs=12,
                    head_bytes=4096,
                    tail_bytes=4096,
                )

            self.assertEqual(scan["status"], "ok")
            self.assertEqual(scan["stats"]["logs_read"], 3)  # big log + crash_copy.log + manual_crash.log
            self.assertEqual(scan["stats"]["context_files_read"], 1)  # AC crash folder pruned!
            self.assertEqual(scan["stats"]["dump_files_meta_count"], 1)
            self.assertEqual(scan["dumps"][0]["size_bytes"], len(dmp_payload))

            big_entry = next(item for item in scan["logs"] if Path(item["path"]).name == "X6Game.log")
            self.assertTrue(big_entry["window_noncontiguous"])
            self.assertIn(b"GPU Crashed or D3D Device Removed", big_entry["head_raw"])
            self.assertIn(b"Shader compilation failed", big_entry["tail_raw"])
            self.assertEqual(len(big_entry["head_raw"]), 4096)
            self.assertEqual(len(big_entry["tail_raw"]), 4096)

            # Feed into pure parsers end-to-end
            ue_p = parse_ue_logs(scan)
            rule_ids = {s["rule_id"] for s in ue_p["signatures"]}
            self.assertTrue({
                "dxgi_device_removed",
                "gpu_crashed_d3d_removed_text",
                "shader_compile_failure",
                "out_of_memory_explicit",
                "status_invalid_image_format_c000007b",
            }.issubset(rule_ids), f"Unexpected rule_ids: {rule_ids}")

            all_raw_concat = b""
            for l in scan["logs"]:
                all_raw_concat += l["head_raw"] + l["tail_raw"]
            for c in scan["contexts"]:
                all_raw_concat += c["xml_raw"]
            self.assertNotIn(b"ini_sentinel_NEVER_READ_777", all_raw_concat)
            self.assertNotIn(b"DMP_BINARY_SENTINEL_SHOULD_NEVER_BE_READ", all_raw_concat)

    def test_10_wer_collector_permission_partial_and_caps(self) -> None:
        with tempfile.TemporaryDirectory(prefix="nikki_m2_wer_test_") as tmp:
            root = Path(tmp)
            pd = root / "ProgramData"
            la = root / "LocalAppData"
            base = pd / "Microsoft" / "Windows" / "WER"
            r_arch = base / "ReportArchive"
            r_queue = base / "ReportQueue"
            good_dir = r_arch / "AppCrash_X6Game-Win64-Shipping.exe_good"
            big_dir = r_queue / "AppCrash_Oversize"
            good_dir.mkdir(parents=True)
            big_dir.mkdir(parents=True)

            small_raw = b"\xff\xfe" + "Version=1\nEventType=APPCRASH\nAppName=X6Game.exe\n".encode("utf-16-le")
            (good_dir / "Report.wer").write_bytes(small_raw)
            (big_dir / "Report.wer").write_bytes(b"\xff\xfe" + b"A" * 100_000)
            # Non-dir decoy file named Report.wer at root should be ignored
            (r_arch / "Report.wer").write_bytes(small_raw)

            real_scandir = __import__("os").scandir
            def fake_scandir(path):
                if Path(path).resolve() == r_queue.resolve():
                    raise PermissionError(5, "Access is denied (simulated)", str(path))
                return real_scandir(path)

            with mock.patch("os.scandir", side_effect=fake_scandir):
                out = collect_wer_files(program_data=str(pd), local_appdata=str(la), max_dirs=10, max_wer_bytes=256 * 1024)
            self.assertEqual(out["status"], "partial")
            self.assertGreaterEqual(out["stats"]["permission_denied_count"], 1)
            self.assertEqual(out["stats"]["reports_read"], 1)
            self.assertEqual(out["reports"][0]["raw"], small_raw)

            # Clean pass without permission errors + small max_wer_bytes to trigger oversize skip.
            out2 = collect_wer_files(program_data=str(pd), local_appdata=str(la), max_dirs=10, max_wer_bytes=2048)
            self.assertEqual(out2["status"], "ok")
            self.assertEqual(out2["stats"]["reports_read"], 1)
            self.assertGreaterEqual(out2["stats"]["skipped_oversize"], 1)

    def test_11_collect_crash_events_ps_contract_and_timeouts(self) -> None:
        self.assertTrue(_PS_EVENTS_SCRIPT.isascii())
        self.assertIn("__CRASH_DAYS__", _PS_EVENTS_SCRIPT)
        self.assertIn("Get-WinEvent", _PS_EVENTS_SCRIPT)
        self.assertIn("catch { $q1 = @() }", _PS_EVENTS_SCRIPT)

        payload = {
            "events": [{"LogName": "System", "ProviderName": "Display", "Id": 4101, "TimeCreated": "2026-12-24T19:12:48Z", "Message": "显示器驱动程序已停止响应"}],
            "counts": {"display_4101": 1},
        }
        fake_proc = _sp.CompletedProcess(args=["ps"], returncode=0, stdout=json.dumps(payload).encode("utf-8"), stderr=b"")

        with mock.patch("scripts.collect_win_cim.subprocess.run", return_value=fake_proc) as m_run:
            res = collect_crash_events(days=14)
            self.assertTrue(res["ok"])
            self.assertEqual(len(res["events"]), 1)
            call_args = m_run.call_args
            cmd = call_args.args[0]
            self.assertTrue(Path(cmd[0]).is_absolute())
            self.assertEqual(Path(cmd[0]).name.lower(), "powershell.exe")
            for flag in ("-NoLogo", "-NoProfile", "-NonInteractive"):
                self.assertIn(flag, cmd)
            self.assertFalse(call_args.kwargs["shell"])
            script_arg = cmd[-1]
            self.assertNotIn("__CRASH_DAYS__", script_arg)
            self.assertIn("AddDays(-14)", script_arg)

        # Invalid days rejected BEFORE subprocess invocation (no injection vector).
        for bad_days in (0, -1, 999, True, "7; Remove-Item C:\\ -Recurse"):
            with mock.patch("scripts.collect_win_cim.subprocess.run") as m_no:
                r_bad = collect_crash_events(days=bad_days)  # type: ignore[arg-type]
                self.assertFalse(r_bad["ok"])
                m_no.assert_not_called()

        # Timeout and OSError degrade gracefully to ok=False without raising.
        with mock.patch("scripts.collect_win_cim.subprocess.run", side_effect=_sp.TimeoutExpired(cmd=["ps"], timeout=5)):
            r_to = collect_crash_events(days=7, timeout=5)
            self.assertFalse(r_to["ok"])
            self.assertIn("超时", r_to["error"])
        with mock.patch("scripts.collect_win_cim.subprocess.run", side_effect=OSError("no ps")):
            r_os = collect_crash_events(days=7)
            self.assertFalse(r_os["ok"])

    def test_12_crash_context_rhi_memory_pcallstack_real_format(self) -> None:
        # Two contexts with different drivers -> verify multi-driver recurrence, local CrashDateTime -> UTC,
        # PCallStack 'Module 0xbase + offset' parsing, MemoryStats ratios, and PaperSDK privacy non-leakage.
        xml_a = """<?xml version="1.0"?>
<FGenericCrashContext><RuntimeProperties>
<CrashType>GPUCrash</CrashType><ErrorMessage>GPU Crash dump Triggered</ErrorMessage>
<CrashDateTime>20261019-223526</CrashDateTime>
<RHI.AdapterName>NVIDIA GeForce RTX 5070</RHI.AdapterName>
<RHI.UserDriverVersion>617.42</RHI.UserDriverVersion><RHI.InternalDriverVersion>32.0.16.1742</RHI.InternalDriverVersion>
<RHI.DriverDate>9-30-2026</RHI.DriverDate><RHI.FeatureLevel>SM5</RHI.FeatureLevel><RHI.RHIName>D3D12</RHI.RHIName>
<MemoryStats.TotalPhysicalGB>16</MemoryStats.TotalPhysicalGB>
<MemoryStats.AvailablePhysical>777879552</MemoryStats.AvailablePhysical>
<MemoryStats.bIsOOM>0</MemoryStats.bIsOOM><SecondsSinceStart>84</SecondsSinceStart>
<PaperSDK.User.OpenID>OPENID_SECRET_NEVER_LEAK_99999</PaperSDK.User.OpenID>
<PaperSDK.User.Account>ACCOUNT_SECRET_NEVER_LEAK_88888</PaperSDK.User.Account>
<Misc.PrimaryGPUBrand>NVIDIA GeForce RTX 5070</Misc.PrimaryGPUBrand>
<PCallStack>X6Game-Win64-Shipping 0x0000000140000000 + de918e
KERNEL32 0x00007fff90030000 + d4f1
nvwgf2umx.dll 0x00007ff911223344 + 12ab</PCallStack>
</RuntimeProperties></FGenericCrashContext>"""
        xml_b = xml_a.replace("20261019-223526", "20260907-134917").replace("617.42", "616.56").replace("777879552", "438222848").replace("<MemoryStats.bIsOOM>0</MemoryStats.bIsOOM>", "<MemoryStats.bIsOOM>1</MemoryStats.bIsOOM>")
        res = parse_crash_contexts([
            {"path": "b.runtime-xml", "xml_raw": xml_b.encode("utf-8"), "mtime_utc": None},
            {"path": "a.runtime-xml", "xml_raw": xml_a.encode("utf-8"), "mtime_utc": None},
        ], [])
        self.assertEqual(res["context_count"], 2)
        # contexts sorted newest first -> a (2026-10-19 22:35:26 local = 14:35:26 UTC) first.
        newest = res["contexts"][0]
        self.assertEqual(newest["occurred_at_utc"], "2026-10-19T14:35:26+00:00")
        self.assertEqual(newest["gpu_brand"], "NVIDIA GeForce RTX 5070")
        self.assertIn("nvwgf2umx.dll", newest["top_modules"])
        self.assertIn("KERNEL32", newest["top_modules"])
        self.assertNotIn("de918e", newest["top_modules"])
        self.assertEqual(newest["rhi"]["driver_build_date"], "2026-09-30")
        self.assertEqual(newest["rhi"]["feature_level"], "SM5")
        self.assertFalse(newest["memory_stats"]["bIsOOM"])
        self.assertAlmostEqual(newest["memory_stats"]["available_ram_ratio"], 0.0453, places=3)

        # Rules per context: newest has ue_gpucrash_context_marker + low_free_ram_pressure + gpu_driver_kernel_module, NOT oom flag.
        self.assertIn("ue_gpucrash_context_marker", newest["matched_rule_ids"])
        self.assertIn("low_free_ram_pressure", newest["matched_rule_ids"])
        self.assertIn("gpu_driver_kernel_module", newest["matched_rule_ids"])
        self.assertNotIn("crashcontext_oom_flag", newest["matched_rule_ids"])
        oldest = res["contexts"][1]
        self.assertIn("crashcontext_oom_flag", oldest["matched_rule_ids"])

        agg = res["aggregates"]
        self.assertTrue(agg["multi_driver_recurrence"])
        self.assertEqual(agg["distinct_user_driver_versions"], ["616.56", "617.42"])
        self.assertTrue(res["rhi_summary"]["multi_driver_recurrence"])
        self.assertEqual(res["rhi_summary"]["latest_rhi"]["driver_version_user"], "617.42")
        self.assertEqual(res["rhi_summary"]["distinct_user_driver_versions_chronological"], ["616.56", "617.42"])

        blob = json.dumps(res, ensure_ascii=False)
        self.assertNotIn("OPENID_SECRET_NEVER_LEAK_99999", blob)
        self.assertNotIn("ACCOUNT_SECRET_NEVER_LEAK_88888", blob)

    def test_13_ue_log_obfuscated_xyp_detection(self) -> None:
        xyp_lines = ["Log file open, 12/24/26 19:10:01"]
        for i in range(80):
            xyp_lines.append(f"_XYP_8KRsWBVjdHxr5kFGJtHALebmcFBQUmtlN7Sxss8WPG2eSEEUrPrnfBst{i:04d}==")
        text = "\n".join(xyp_lines) + "\n"
        res = parse_ue_logs({
            "status": "ok",
            "logs": [{"path": r"H:\X6Game\Saved\Logs\X6Game.log", "source_kind": "install_saved_logs",
                      "mtime_utc": "2026-12-24T19:12:45+00:00", "head_raw": text.encode("utf-8"), "tail_raw": b"",
                      "window_noncontiguous": False}],
            "stats": {},
        })
        self.assertTrue(res["obfuscated_log_observed"])
        self.assertGreater(res["obfuscated_line_ratio"], 0.95)
        self.assertIsNotNone(res["obfuscation_note"])
        self.assertEqual(res["signatures"], [])


if __name__ == "__main__":
    unittest.main()
