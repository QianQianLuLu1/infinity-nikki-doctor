"""M2 integration & edge-case tests: sandbox E2E, CLI negative args, degraded mode, parser boundaries.

Zero skips. All subprocess tests use `-B` + PYTHONDONTWRITEBYTECODE and isolated temp dirs.
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

ENTRY = SKILL_ROOT / "tests" / "fixture_cli.py"
FIXTURES = SKILL_ROOT / "tests"

import scripts.run_diagnosis as run_diagnosis  # noqa: E402
from scripts import collect_log_source_scan as log_source_scan  # noqa: E402
from scripts.collect_log_source_scan import MAX_CONTEXT_XML_BYTES, collect_log_sources  # noqa: E402
from scripts.parse_crash_context_parser import parse_crash_contexts  # noqa: E402
from scripts.parse_crash_correlator import compare_driver_versions  # noqa: E402
from scripts.parse_event_log_parser import parse_crash_events  # noqa: E402
from scripts.parse_wer_parser import decode_wer_bytes, parse_wer_reports  # noqa: E402
from scripts.validate import (  # noqa: E402
    ValidationError,
    validate_crash_days,
    validate_log_path,
    validate_symptom_hint,
)


class TestSandboxE2E(unittest.TestCase):
    def test_sandbox_e2e_json_and_markdown_privacy_and_no_forbidden_file_touch(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            install_dir = base / "FakeInfinityNikki"
            logs_dir = install_dir / "X6Game" / "Saved" / "Logs"
            crashes_dir = install_dir / "X6Game" / "Saved" / "Crashes" / "UECC-TEST-001"
            config_dir = install_dir / "X6Game" / "Saved" / "Config" / "WindowsClient"
            for d in (logs_dir, crashes_dir, config_dir):
                d.mkdir(parents=True, exist_ok=True)

            real_user = os.environ.get("USERNAME") or "RealPCUser"
            ue_bytes = (FIXTURES / "sample_ue_gpu_crash.log").read_bytes()
            extra_log_lines = (
                "\r\n[2026.12.24-19.20.00:000]LogWindows: Error: Unhandled Exception: 0x887A0005 / DXGI_ERROR_DEVICE_REMOVED\r\n"
                f"[2026.12.24-19.20.01:000]LogTemp: Contact=player_secret_12345@example.com TraceId=0123456789abcdef0123456789abcdef SessionGuid=123e4567-e89b-12d3-a456-426614174000\r\n"
                r"[2026.12.24-19.20.02:000]LogTemp: DumpPath=C:\Users\RealUserName\Desktop\玩家私密目录\trace.txt"
                "\r\n"
                f"[2026.12.24-19.20.03:000]LogTemp: LocalOperator={real_user} 驱动版本 31.0.15.4617\r\n"
            ).encode("utf-8")
            log_file = logs_dir / "X6Game.log"
            log_file.write_bytes(ue_bytes + extra_log_lines)

            # CrashContext fixture + PaperSDK privacy node injected into XML (parser allowlist must ignore it).
            ctx_raw = (FIXTURES / "sample_crash_context.runtime-xml").read_bytes().decode("utf-8", errors="replace")
            ctx_injected = re.sub(
                r"</([A-Za-z0-9_]+)>\s*$",
                r"<PaperSDK.User.OpenID>SANDBOX_OPENID_SECRET_998877</PaperSDK.User.OpenID></\1>",
                ctx_raw.strip(),
                count=1,
            )
            ctx_file = crashes_dir / "CrashContext.runtime-xml"
            ctx_file.write_text(ctx_injected, encoding="utf-8")

            # Files that must NEVER be read (content sentinels) and never modified (stat sentinels).
            pso_file = install_dir / "X6Game" / "Saved" / "PSOVersion.ini"
            pso_file.write_bytes(b"TOP_SECRET_PSO_SENTINEL_7788")
            ini_file = config_dir / "Engine.ini"
            ini_file.write_bytes(b"INI_SECRET_SENTINEL_NEVER_READ_5566")
            dmp_file = crashes_dir / "SandboxCrash.dmp"
            dmp_file.write_bytes(b"DMP_BINARY_SENTINEL_SHOULD_NEVER_BE_READ" + bytes(range(256)))

            watched = [log_file, ctx_file, pso_file, ini_file, dmp_file]
            stat_before = {str(p): (p.lstat().st_size, p.lstat().st_mtime_ns, p.lstat().st_mode) for p in watched}
            pso_bytes_before = pso_file.read_bytes()
            dmp_bytes_before = dmp_file.read_bytes()

            env = dict(os.environ)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            # Piped stdout must match the UTF-8 decoder below even on a GBK Windows host.
            env["PYTHONIOENCODING"] = "utf-8"

            # 1) JSON stdout run with --game-path, --log-path, --crash-days, --symptom-hint
            hint_text = "开启光追后进入关卡闪退 SecretHintKeyword9911"
            p_json = subprocess.run(
                [
                    sys.executable, "-B", str(ENTRY),
                    "--game-path", str(install_dir),
                    "--log-path", str(logs_dir),
                    "--crash-days", "14",
                    "--symptom-hint", hint_text,
                    "--format", "json",
                ],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=90, cwd=str(base), env=env,
            )
            self.assertEqual(p_json.returncode, 0, msg=f"stderr={p_json.stderr[:2000]}")
            rep = json.loads(p_json.stdout)
            for key in (
                "schema_version", "skill_version", "mode", "redaction", "write_policy", "game_discovery",
                "system", "gpu", "storage", "processes", "shader_caches", "game_layout", "top_reasons",
                "advice_summary", "probes", "crash_evidence", "crash_classification", "guide_cards",
                "official_known_issues", "input",
            ):
                self.assertIn(key, rep, f"缺少顶层键 {key}")
            self.assertEqual(rep["schema_version"], "m2.v1")
            self.assertEqual(rep["mode"], "M2_READ_ONLY")
            self.assertEqual(rep["skill_version"], "0.12.0")
            self.assertTrue(1 <= len(rep["top_reasons"]) <= 3)
            self.assertTrue(all(item["evidence"] and not item["is_fallback_assumption"]
                                for item in rep["top_reasons"]))
            self.assertEqual(len(rep["crash_classification"]["dimensions"]), 6)
            self.assertEqual(rep["input"]["crash_days"], 14)
            self.assertTrue(rep["input"]["symptom_hint_supplied"])
            self.assertTrue(rep["input"]["extra_log_path_supplied"])
            catalog = json.loads((SKILL_ROOT / "assets/official_known_issues.json").read_text(encoding="utf-8"))
            self.assertEqual([item["issue_id"] for item in catalog["items"]],
                             [item["issue_id"] for item in rep["official_known_issues"]])
            self.assertGreaterEqual(len(rep["guide_cards"]), 5)

            # Privacy & sentinel checks on JSON stdout
            forbidden_literals = [
                "TOP_SECRET_PSO_SENTINEL_7788",
                "DMP_BINARY_SENTINEL_SHOULD_NEVER_BE_READ",
                "INI_SECRET_SENTINEL_NEVER_READ_5566",
                "player_secret_12345@example.com",
                "0123456789abcdef0123456789abcdef",
                "123e4567-e89b-12d3-a456-426614174000",
                "RealUserName",
                "玩家私密目录",
                "SANDBOX_OPENID_SECRET_998877",
                "SecretHintKeyword9911",
                "PSOVersion.ini 内容",
            ]
            for lit in forbidden_literals:
                self.assertNotIn(lit, p_json.stdout, f"JSON 输出泄露哨兵/隐私字面量：{lit}")
            if real_user and len(real_user) >= 2:
                self.assertNotIn(real_user, p_json.stdout, "JSON 输出泄露本机真实用户名")

            # Key technical strings & driver versions NOT over-redacted
            self.assertIn("0x887A0005", p_json.stdout)
            self.assertIn("546.17", p_json.stdout)
            self.assertIn("31.0.15.4617", p_json.stdout)
            self.assertTrue(rep["crash_evidence"]["evidence_available"])
            self.assertTrue(rep["write_policy"]["diagnostic_never_invokes_clean_cache"])

            # 2) Default Markdown stdout + --output export run
            out_md = base / "sandbox_m2_report.md"
            p_md = subprocess.run(
                [
                    sys.executable, "-B", str(ENTRY),
                    "--game-path", str(install_dir),
                    "--log-path", str(logs_dir),
                    "--output", str(out_md),
                ],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=90, cwd=str(base), env=env,
            )
            self.assertEqual(p_md.returncode, 0, msg=f"stderr={p_md.stderr[:2000]}")
            self.assertTrue(out_md.exists())
            md_file_text = out_md.read_text(encoding="utf-8")
            self.assertIn("# 《无限暖暖》PC 闪退诊断与修复方案", md_file_text)
            self.assertIn("可能原因", md_file_text)
            self.assertIn("崩溃证据关联", md_file_text)
            self.assertNotIn("Start-Process", md_file_text)
            self.assertNotIn("os.startfile", md_file_text)
            for lit in forbidden_literals:
                self.assertNotIn(lit, md_file_text)
                self.assertNotIn(lit, p_md.stdout)
            if real_user and len(real_user) >= 2:
                self.assertNotIn(real_user, md_file_text)

            # Verify watched files completely untouched (size, mtime_ns, mode, bytes)
            for p in watched:
                st = p.lstat()
                self.assertEqual((st.st_size, st.st_mtime_ns, st.st_mode), stat_before[str(p)], f"文件元数据被修改：{p}")
            self.assertEqual(pso_file.read_bytes(), pso_bytes_before)
            self.assertEqual(dmp_file.read_bytes(), dmp_bytes_before)

            # Verify zero __pycache__ generated inside skill directory by subprocess runs
            self.assertFalse(any((SKILL_ROOT / "scripts").rglob("__pycache__")), "不应生成 __pycache__")


class TestCliNegativeParameters(unittest.TestCase):
    def _run_main_no_probe(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(run_diagnosis, "collect_raw_cim", side_effect=AssertionError("参数校验失败前绝不启动 CIM PowerShell 探针")), \
             mock.patch.object(run_diagnosis, "collect_crash_events", side_effect=AssertionError("参数校验失败前绝不查询事件日志")):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = run_diagnosis.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_crash_days_invalid_values_exit_2_pre_probe(self):
        for bad in ("0", "91", "abc", "-1", "1.5", ""):
            code, out, err = self._run_main_no_probe(["--crash-days", bad, "--format", "json"])
            self.assertEqual(code, 2, f"--crash-days {bad!r} 应退出 2")
            self.assertEqual(out, "")
            self.assertIn("参数校验失败", err)

        # Boundary valid values accepted by pure validator
        self.assertEqual(validate_crash_days("1"), 1)
        self.assertEqual(validate_crash_days("90"), 90)
        self.assertEqual(validate_crash_days(7), 7)
        for bad_obj in (True, False, 1.5, None):
            with self.assertRaises(ValidationError):
                validate_crash_days(bad_obj)

    def test_log_path_invalid_values_exit_2_pre_probe(self):
        with tempfile.TemporaryDirectory() as t:
            base = Path(t)
            reg_file = base / "plain_file.log"
            reg_file.write_text("hello", encoding="utf-8")
            ac_dir = base / "EasyAntiCheat"
            ac_dir.mkdir()
            system_root = os.environ.get("SystemRoot", r"C:\Windows")
            for bad in (
                str(base / "not_exist_dir"),
                str(reg_file),
                system_root,
                str(Path(system_root) / "System32"),
                str(ac_dir),
                "",
            ):
                code, out, err = self._run_main_no_probe(["--log-path", bad, "--format", "json"])
                self.assertEqual(code, 2, f"--log-path {bad!r} 应退出 2")
                self.assertEqual(out, "")
                self.assertIn("参数校验失败", err)

            # Symlink --log-path mock rejection at validate layer
            with mock.patch("scripts.validate.is_reparse_or_link", return_value=True):
                with self.assertRaises(ValidationError):
                    validate_log_path(str(base))

    def test_symptom_hint_invalid_values_exit_2_pre_probe(self):
        for bad in ("", "   ", "x" * 201, "bad\nline", "bad\tchar", "bad\r\nline"):
            code, out, err = self._run_main_no_probe(["--symptom-hint", bad, "--format", "json"])
            self.assertEqual(code, 2, f"--symptom-hint {bad!r} 应退出 2")
            self.assertEqual(out, "")
            self.assertIn("参数校验失败", err)

        self.assertEqual(validate_symptom_hint("  光追闪退  "), "光追闪退")
        self.assertEqual(len(validate_symptom_hint("x" * 200)), 200)


class TestGameNotFoundGracefulDegradation(unittest.TestCase):
    def test_game_not_found_and_empty_evidence_has_no_ranked_cause(self):
        minimal_blocks = {
            "gpus": [{"Name": "NVIDIA GeForce RTX 4070", "PNPDeviceID": r"PCI\VEN_10DE&DEV_2786", "DriverVersion": "32.0.15.6590", "DriverDate": "2026-11-20T00:00:00Z"}],
            "gpu_preferences": {"x6game-win64-shipping.exe": "GpuPreference=2;"},
            "logical_disks": [{"DeviceID": "D:", "Size": 500 * (1024 ** 3), "FreeSpace": 300 * (1024 ** 3), "FileSystem": "NTFS"}],
            "processes": [{"ProcessName": "explorer.exe"}],
            "os": [{"TotalVisibleMemorySize": 33554432, "FreePhysicalMemory": 20000000, "Caption": "Microsoft Windows 11"}],
            "computer_system": [{"TotalPhysicalMemory": 34359738368, "AutomaticManagedPagefile": True, "Manufacturer": "TestOEM"}],
            "physical_memory": [{"Capacity": 17179869184}, {"Capacity": 17179869184}],
            "pagefile_usage": [{"AllocatedBaseSize": 16384, "CurrentUsage": 1024, "PeakUsage": 2048}],
        }
        fake_discovery = {
            "found": False, "source": None, "install_dir": None, "x6game_dir": None,
            "steam_libraries": [], "notes": ["模拟：本机未安装且无法自动发现游戏目录"],
        }
        fake_logs = {"status": "ok", "logs": [], "contexts": [], "dumps": [], "stats": {"candidate_log_files": 0, "logs_read": 0}}
        fake_events = {"ok": True, "status": "ok", "events": [], "count": 0}
        fake_wer = {"status": "ok", "reports": [], "stats": {}}

        with tempfile.TemporaryDirectory() as la_tmp, \
             mock.patch.dict(os.environ, {"LOCALAPPDATA": la_tmp}), \
             mock.patch.object(run_diagnosis, "collect_raw_cim", return_value={"ok": True, "blocks": minimal_blocks, "block_errors": {}}), \
             mock.patch.object(run_diagnosis, "discover_game_path", return_value=fake_discovery), \
             mock.patch.object(run_diagnosis, "collect_log_sources", return_value=fake_logs), \
             mock.patch.object(run_diagnosis, "collect_crash_events", return_value=fake_events), \
             mock.patch.object(run_diagnosis, "collect_wer_files", return_value=fake_wer), \
             mock.patch.object(run_diagnosis, "inspect_game_layout", return_value={"available": False, "notes": ["游戏未安装"]}):
            args = run_diagnosis.build_parser().parse_args(["--format", "json"])
            rep = run_diagnosis.run_diagnostic(args)

        self.assertFalse(rep["crash_evidence"]["evidence_available"])
        self.assertIsNone(rep["crash_classification"]["leading_dimension"])
        self.assertEqual(rep["crash_classification"]["classification_status"], "insufficient_evidence")
        self.assertIn("static_env_only", rep["crash_classification"]["basis_note"])
        self.assertEqual(rep["top_reasons"], [])
        self.assertEqual(rep["analysis"]["status"], "insufficient")
        self.assertIn("时间", str(rep["advice_summary"]["immediate"]))
        # Remains redacted-safe & JSON serializable
        js = json.dumps(rep, ensure_ascii=False)
        self.assertGreater(len(js), 100)


class TestParserBoundaryMatrix(unittest.TestCase):
    def test_01_oversize_crash_context_never_read_and_malformed_xml_tolerated(self):
        with tempfile.TemporaryDirectory() as t:
            install_dir = Path(t) / "Game"
            cdir = install_dir / "X6Game" / "Saved" / "Crashes" / "UECC-BIG"
            ldir = install_dir / "X6Game" / "Saved" / "Logs"
            cdir.mkdir(parents=True)
            ldir.mkdir(parents=True)

            big_xml = b"<FGenericCrashContext>" + (b"<pad>1234567890</pad>" * 60000) + b"</FGenericCrashContext>"
            self.assertGreater(len(big_xml), MAX_CONTEXT_XML_BYTES)
            big_file = cdir / "CrashContext.runtime-xml"
            big_file.write_bytes(big_xml)

            # Also drop a valid small .log with a sentinel that must NOT be touched via oversized budget
            (ldir / "A.log").write_bytes(b"LogD3D12RHI: normal line\n" * 100)

            # Track open() calls targeting big_file
            real_open = open
            opened_paths: list[str] = []

            def tracking_open(file, *args, **kwargs):
                opened_paths.append(str(file))
                return real_open(file, *args, **kwargs)

            with mock.patch("builtins.open", tracking_open):
                res = collect_log_sources(install_dir=str(install_dir), max_log_files=8)

            self.assertEqual(res["stats"]["skipped_oversize_context"], 1)
            self.assertEqual(res["stats"]["context_files_read"], 0)
            self.assertEqual(res["contexts"], [])
            self.assertFalse(any("CrashContext.runtime-xml" in p for p in opened_paths), "超大 CrashContext XML 绝不可被 open 读取！")

        # Malformed / truncated XML at parser layer -> parse_errors counted, no exception, no raw dump leak
        bad_raw = [{"xml_raw": b"<FGenericCrashContext><ErrorMessage>Unclosed tag...", "mtime_utc": "2026-12-20T00:00:00+00:00"}]
        parsed = parse_crash_contexts(bad_raw, [{"name": "U.dmp", "size_bytes": 1024, "mtime_utc": "2026-12-20T00:00:00+00:00"}])
        self.assertEqual(parsed["context_count"], 0)
        self.assertGreaterEqual(parsed.get("parse_errors", 0), 1)
        self.assertNotIn("xml_raw", json.dumps(parsed))

    def test_02_wer_encodings_and_invalid_eventtime_fallback(self):
        text = decode_wer_bytes((FIXTURES / "sample_wer_appcrash.wer").read_bytes())
        mtime = "2026-12-20T08:00:00+00:00"

        encodings = {
            "utf16le_bom": b"\xff\xfe" + text.encode("utf-16-le"),
            "utf16be_bom": b"\xfe\xff" + text.encode("utf-16-be"),
            "utf8_bom": b"\xef\xbb\xbf" + text.encode("utf-8"),
            "utf8_no_bom": text.encode("utf-8"),
            "utf16le_no_bom": text.encode("utf-16-le"),
        }
        for label, raw_b in encodings.items():
            res = parse_wer_reports({"reports": [{"raw": raw_b, "dir_name": "AppCrash_X6Game", "mtime_utc": mtime}], "stats": {}})
            self.assertEqual(res["kept_count"], 1, f"{label} 编码应正确解析并保留 AppCrash 报告")

        # Invalid EventTime falls back to file mtime_utc
        lines = text.splitlines()
        replaced = False
        new_lines = []
        for ln in lines:
            if ln.startswith("EventTime="):
                new_lines.append("EventTime=NOT_A_VALID_FILETIME_XYZ")
                replaced = True
            else:
                new_lines.append(ln)
        if not replaced:
            new_lines.insert(0, "EventTime=NOT_A_VALID_FILETIME_XYZ")
        bad_t_text = "\n".join(new_lines)
        res2 = parse_wer_reports({"reports": [{
            "raw": b"\xff\xfe" + bad_t_text.encode("utf-16-le"),
            "dir_name": "AppCrash_X6Game",
            "mtime_utc": mtime,
        }], "stats": {}})
        self.assertEqual(res2["kept_count"], 1)
        self.assertEqual(res2["reports"][0]["occurred_at_utc"], mtime, "非法 EventTime 必须回退到 mtime_utc")

    def test_03_event_log_empty_chinese_english_10k_and_anticheat_filter(self):
        fixture_events = json.loads((FIXTURES / "sample_events.json").read_text(encoding="utf-8"))
        zh_ev = copy.deepcopy(fixture_events[0])  # Chinese Application Error X6Game
        en_ev = {
            "LogName": "Application", "ProviderName": "Application Error", "Id": 1000,
            "TimeCreated": "2026-12-24T19:00:00Z",
            "Message": "Faulting application name: X6Game-Win64-Shipping.exe, version: 1.0.0.0\nFaulting module name: nvwgf2umx.dll, version: 32.0.15.4617\nException code: 0xc0000005",
        }
        empty_msg = {"LogName": "Application", "ProviderName": "Application Error", "Id": 1000, "TimeCreated": "2026-12-24T19:01:00Z", "Message": ""}
        long_10k = {"LogName": "Application", "ProviderName": "Application Error", "Id": 1000, "TimeCreated": "2026-12-24T19:02:00Z",
                    "Message": "Faulting application name: X6Game-Win64-Shipping.exe\nException code: 0xc0000005\n" + ("X" * 10000)}
        chrome_ev = {"LogName": "Application", "ProviderName": "Application Error", "Id": 1000, "TimeCreated": "2026-12-24T19:03:00Z",
                     "Message": "Faulting application name: chrome.exe, version: 131.0.0.0\nFaulting module name: chrome.dll\nException code: 0xc0000005"}
        ac_ev = {"LogName": "Application", "ProviderName": "Application Error", "Id": 1000, "TimeCreated": "2026-12-24T19:04:00Z",
                 "Message": "Faulting application name: EasyAntiCheat_Setup.exe\nFaulting module name: ACE-BASE.sys\nException code: 0xc0000005"}

        res = parse_crash_events({"ok": True, "events": [zh_ev, en_ev, empty_msg, long_10k, chrome_ev, ac_ev]}, days=7)
        self.assertIsInstance(res["kept_count"], int)
        self.assertGreaterEqual(res["kept_count"], 2)
        self.assertGreaterEqual(res["filtered_unrelated_count"], 2, "chrome 与反作弊崩溃应被过滤计数")
        js = json.dumps(res, ensure_ascii=False)
        self.assertNotIn("EasyAntiCheat", js)
        self.assertNotIn("ACE-BASE", js)
        self.assertNotIn("chrome.exe", js)
        self.assertLess(len(js), 250000, "超长 10k 单行事件输出应受控（摘要/摘录截断）")
        # Valid signature from Chinese & English X6Game events extracted
        self.assertGreaterEqual(len(res["signatures"]), 1)

    def test_04_log_collector_symlink_reparse_permission_and_budget(self):
        with tempfile.TemporaryDirectory() as t:
            install_dir = Path(t) / "Game"
            ldir = install_dir / "X6Game" / "Saved" / "Logs"
            ldir.mkdir(parents=True)
            for i in range(4):
                (ldir / f"log_{i}.log").write_bytes((f"LogD3D12RHI: line {i} marker\n".encode("utf-8")) * 150)

            # max_log_files count cap alone
            res_cnt = collect_log_sources(install_dir=str(install_dir), max_log_files=1)
            self.assertLessEqual(len(res_cnt["logs"]), 1)

            # Byte budget: always guarantees first log is read, then truncates before exceeding total_byte_budget on 2nd file.
            res_b = collect_log_sources(install_dir=str(install_dir), max_log_files=8, total_byte_budget=2600, head_bytes=1024, tail_bytes=1024)
            self.assertTrue(res_b["stats"]["truncated_by_budget"])
            self.assertEqual(len(res_b["logs"]), 1)
            self.assertEqual(res_b["status"], "partial")

            # PermissionError on scandir -> partial with errors_count >= 1, no uncaught exception
            real_scandir = os.scandir

            def denied_scandir(path):
                if str(path).lower().endswith("logs"):
                    raise PermissionError("mock denied access to Logs folder")
                return real_scandir(path)

            with mock.patch("scripts.collect_log_source_scan.os.scandir", denied_scandir):
                res_p = collect_log_sources(install_dir=str(install_dir), max_log_files=8)
            self.assertEqual(res_p["status"], "partial")
            self.assertGreaterEqual(res_p["stats"]["errors_count"], 1)

            # Symlink/reparse on one log file via lstat mock -> skipped, content never read
            real_lstat = Path.lstat
            target_log = str(ldir / "log_0.log")

            class _StWrap:
                def __init__(self, base_st):
                    self._v = tuple(base_st)
                    self.st_mode = stat.S_IFLNK | 0o777
                    self.st_size = base_st.st_size
                    self.st_mtime = base_st.st_mtime
                    self.st_mtime_ns = getattr(base_st, "st_mtime_ns", int(base_st.st_mtime * 1e9))
                    self.st_file_attributes = 0x400

                def __getitem__(self, idx):
                    return self._v[idx]

            def fake_lstat(self_p):
                st = real_lstat(self_p)
                if str(self_p) == target_log:
                    return _StWrap(st)
                return st

            with mock.patch.object(Path, "lstat", fake_lstat):
                res_l = collect_log_sources(install_dir=str(install_dir), max_log_files=8)
            read_paths = [str(x.get("path")) for x in res_l["logs"]]
            self.assertNotIn(target_log, read_paths, "符号链接/重解析日志文件不得被读取")
            self.assertGreaterEqual(res_l["stats"]["skipped_links"], 1)

    def test_05_compare_driver_versions_none_and_tail_semantics(self):
        self.assertFalse(compare_driver_versions("31.0.15.4617", None, "32.0.15.4617")["driver_changed_since_log"])
        self.assertTrue(compare_driver_versions("32.0.15.4617", None, "32.0.15.6094")["driver_changed_since_log"])


if __name__ == "__main__":
    unittest.main()
