"""CLI validation, exit codes, static red-line AST audit, and zero-write E2E tests (M1+M2)."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
ENTRY = SKILL_ROOT / "scripts" / "run_diagnosis.py"
SCRIPTS_DIR = SKILL_ROOT / "scripts"

NETWORK_MODULES = {"socket", "urllib", "requests", "http", "aiohttp", "ftplib", "telnetlib", "smtplib"}
FORBIDDEN_IMPORT_ROOTS = NETWORK_MODULES | {"asyncio", "webbrowser", "ctypes", "cffi", "winreg"}

# Global forbidden bare attribute calls (no module may call these).
FORBIDDEN_MUTATING_ATTRS = {
    "write_text", "write_bytes", "touch", "chmod", "utime", "lchmod",
    "symlink_to", "hardlink_to", "makedirs",
}
FORBIDDEN_OS_ATTRS = {
    "remove", "unlink", "rename", "replace", "rmdir", "mkdir", "makedirs",
    "chmod", "utime", "system", "popen", "kill",
}
FORBIDDEN_PROC_ATTRS = {"kill", "terminate", "send_signal"}

# Module-specific mutator permission table (AST enforced).
ALLOWED_MKDIR_MODULES = {"clean_backup.py", "clean_restore.py", "repair_local.py", "validate.py"}
ALLOWED_UNLINK_RMDIR_MODULE = "clean_cleaner.py"
ALLOWED_SHUTIL_CALLS_BY_MODULE = {
    "clean_backup.py": {"shutil.copyfile"},
    "clean_restore.py": {"shutil.copyfileobj"},
    "clean_safety.py": {"shutil.disk_usage"},
}
ALLOWED_READ_OPEN_MODULES = {
    "clean_backup.py",
    "clean_restore.py",
    "collect_log_source_scan.py",
    "collect_wer_files.py",
    "collect_summary.py",
    "collect_monitor.py",
    "collect_game_config.py",
    "collect_dump_structure.py",
}
EXPECTED_CLEAN_PY_FILES = {
    "clean_backup.py", "clean_cache.py", "clean_cleaner.py", "clean_report_clean.py", "clean_restore.py", "clean_safety.py",
}

FORBIDDEN_PS_TOKENS = [
    "set-itemproperty", "new-item", "remove-item", "stop-process", "invoke-cimmethod",
    "reg add", "reg delete", "net stop", "sc.exe", "set-content", "out-file",
    "add-content", "new-itemproperty", "remove-itemproperty", "set-acl", "start-process",
    "invoke-webrequest", "invoke-restmethod", "openprocess", "writeprocessmemory",
    "terminateprocess", "virtualallocex", "createremotethread", "adjusttokenprivileges",
    "stop-service", "set-service", "restart-service", "clear-eventlog", "wevtutil",
    "logman", "takeown", "icacls", "attrib.exe", "taskkill",
]
ALLOWED_PS_CMDLETS = {
    "Get-CimInstance", "Get-Volume", "Get-Partition", "Get-PhysicalDisk", "Get-Process",
    "Get-ItemProperty", "Get-WinEvent", "Get-Date", "Select-Object", "Where-Object",
    "ConvertTo-Json", "Invoke-Block", "New-Object",
}


def _attr_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _dotted_name(node: ast.AST) -> str:
    parts = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
    return ".".join(reversed(parts))


def snapshot_hashes(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


class TestCliAndRedlines(unittest.TestCase):
    def run_cli(self, *extra_args: str, cwd: str | None = None) -> subprocess.CompletedProcess:
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        return subprocess.run(
            [sys.executable, "-B", str(SKILL_ROOT / "tests" / "fixture_cli.py"), *extra_args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            cwd=cwd,
            env=env,
        )

    def test_invalid_game_path_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            nonexistent = base / "not_exist_dir"
            res = self.run_cli("--game-path", str(nonexistent))
            self.assertEqual(res.returncode, 2)
            self.assertEqual(res.stdout, "")
            self.assertIn("参数校验失败", res.stderr)

            regular_file = base / "some_file.txt"
            regular_file.write_text("hello", encoding="utf-8")
            res2 = self.run_cli("--game-path", str(regular_file))
            self.assertEqual(res2.returncode, 2)

            ac_dir = base / "EasyAntiCheat"
            ac_dir.mkdir()
            res3 = self.run_cli("--game-path", str(ac_dir))
            self.assertEqual(res3.returncode, 2)
            self.assertIn("参数校验失败", res3.stderr)

    def test_output_path_safety_exit_2_and_overwrite_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            game_root = base / "FakeGame"
            (game_root / "X6Game").mkdir(parents=True)

            # 1) Inside game install directory
            target_in_game = game_root / "report.md"
            r1 = self.run_cli("--game-path", str(game_root), "--output", str(target_in_game))
            self.assertEqual(r1.returncode, 2)
            self.assertFalse(target_in_game.exists())

            # 2) Non-.md suffix
            r2 = self.run_cli("--game-path", str(game_root), "--output", str(base / "out.txt"))
            self.assertEqual(r2.returncode, 2)

            # 3) Non-existent parent directory (must NOT auto-create)
            missing_parent_target = base / "no_such_parent" / "out.md"
            r3 = self.run_cli("--game-path", str(game_root), "--output", str(missing_parent_target))
            self.assertEqual(r3.returncode, 2)
            self.assertFalse((base / "no_such_parent").exists())

            # 4) Existing target without --force must not change a single byte
            existing = base / "existing_report.md"
            existing.write_text("ORIGINAL_CONTENT_KEEP_ME", encoding="utf-8")
            before_hash = hashlib.sha256(existing.read_bytes()).hexdigest()
            r4 = self.run_cli("--game-path", str(game_root), "--output", str(existing))
            self.assertEqual(r4.returncode, 2)
            self.assertEqual(hashlib.sha256(existing.read_bytes()).hexdigest(), before_hash)
            self.assertEqual(existing.read_text(encoding="utf-8"), "ORIGINAL_CONTENT_KEEP_ME")

            # 5) With explicit --force outside game dir -> succeeds and produces redacted Markdown
            r5 = self.run_cli("--game-path", str(game_root), "--output", str(existing), "--force")
            self.assertEqual(r5.returncode, 0, msg=r5.stderr)
            content = existing.read_text(encoding="utf-8")
            self.assertIn("# 《无限暖暖》PC 闪退诊断与修复方案", content)
            self.assertNotIn(str(game_root), content)
            self.assertNotIn("Start-Process", content)

            # 6) Protected anti-cheat path output refused
            ac_target = base / "BattlEye" / "out.md"
            r6 = self.run_cli("--game-path", str(game_root), "--output", str(ac_target))
            self.assertEqual(r6.returncode, 2)

            # 7) steamapps directory segment refused for --output
            steam_out = base / "steamapps" / "out.md"
            r7 = self.run_cli("--game-path", str(game_root), "--output", str(steam_out))
            self.assertEqual(r7.returncode, 2)
            self.assertFalse(steam_out.exists())

    def test_no_redact_restrictions(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_md = str(Path(tmp) / "should_not_exist.md")
            r1 = self.run_cli("--no-redact")
            self.assertEqual(r1.returncode, 2)

            r2 = self.run_cli("--no-redact", "--format", "json", "--output", out_md)
            self.assertEqual(r2.returncode, 2)
            self.assertFalse(Path(out_md).exists())

            # Positive local-only JSON unredacted to stdout is permitted.
            r3 = self.run_cli("--no-redact", "--format", "json")
            self.assertEqual(r3.returncode, 0, msg=r3.stderr)
            payload = json.loads(r3.stdout)
            self.assertFalse(payload["redaction"]["applied"])
            self.assertEqual(payload["mode"], "M2_READ_ONLY")

    def test_default_json_redacted_and_schema_fields(self):
        r = self.run_cli("--format", "json")
        self.assertEqual(r.returncode, 0, msg=r.stderr)
        payload = json.loads(r.stdout)
        for key in (
            "schema_version", "skill_version", "mode", "redaction", "write_policy",
            "game_discovery", "system", "gpu", "storage", "processes", "shader_caches",
            "game_layout", "top_reasons", "advice_summary", "probes", "scope_notice",
            "crash_evidence", "crash_classification", "guide_cards", "official_known_issues",
        ):
            self.assertIn(key, payload)
        self.assertEqual(payload["schema_version"], "m2.v1")
        self.assertEqual(payload["mode"], "M2_READ_ONLY")
        self.assertTrue(payload["redaction"]["applied"])
        self.assertLessEqual(len(payload["top_reasons"]), 3)
        self.assertFalse(any(row["is_fallback_assumption"] for row in payload["top_reasons"]))
        self.assertNotIn("public", payload["knowledge"])
        self.assertEqual(len(payload["crash_classification"]["dimensions"]), 6)
        self.assertGreaterEqual(len(payload["guide_cards"]), 5)
        self.assertTrue(payload["write_policy"]["default_zero_write"])
        self.assertFalse(payload["write_policy"]["caches_cleaned"])
        self.assertFalse(payload["write_policy"]["game_directory_modified"])
        self.assertFalse(payload["write_policy"]["registry_or_system_policy_modified"])
        raw_user = os.environ.get("USERNAME", "")
        if raw_user and len(raw_user) >= 3:
            self.assertNotIn(raw_user, r.stdout)
        self.assertNotIn("Start-Process", r.stdout)

    def test_static_redline_ast_audit(self):
        py_files = sorted(SCRIPTS_DIR.rglob("*.py"))
        self.assertGreater(len(py_files), 10)

        # M1: clean_*.py is EXACTLY the 6 authorized Python modules.
        clean_py = sorted(SCRIPTS_DIR.glob("clean_*.py"))
        self.assertEqual({p.name for p in clean_py}, EXPECTED_CLEAN_PY_FILES)

        for py_file in py_files:
            rel = py_file.relative_to(SCRIPTS_DIR).as_posix()
            source = py_file.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(py_file))

            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        root_mod = alias.name.split(".")[0].lower()
                        self.assertNotIn(root_mod, FORBIDDEN_IMPORT_ROOTS, f"{rel} 禁止导入网络/危险库 {alias.name}")
                        if root_mod == "subprocess":
                            self.assertIn(rel, ("collect_win_cim.py", "repair_local.py"))
                        if rel == "clean_cleaner.py":
                            self.assertNotEqual(root_mod, "shutil", "cleaner.py 禁止导入 shutil")

                elif isinstance(node, ast.ImportFrom):
                    root_mod = (node.module or "").split(".")[0].lower()
                    self.assertNotIn(root_mod, FORBIDDEN_IMPORT_ROOTS, f"{rel} 禁止 from 导入危险库 {node.module}")
                    if rel == "clean_cleaner.py" and root_mod == "shutil":
                        self.fail("cleaner.py 禁止 from shutil import ...")

                elif isinstance(node, ast.Call):
                    dotted = _dotted_name(node.func)
                    attr = _attr_name(node.func)

                    # System probes and the separately approved Windows helper only.
                    if dotted.startswith("subprocess."):
                        self.assertIn(rel, ("collect_win_cim.py", "repair_local.py"))
                        if rel == "repair_local.py":
                            self.assertEqual(dotted, "subprocess.run")
                            self.assertNotIn("shell", [kw.arg for kw in node.keywords])
                            self.assertIn('"-File", str(helper)', ast.get_source_segment(source, node))

                    # os dangerous commands / exec / spawn / startfile forbidden everywhere
                    if (
                        dotted in ("os.system", "os.popen", "os.startfile", "os.kill")
                        or dotted.startswith("os.exec")
                        or dotted.startswith("os.spawn")
                    ):
                        self.fail(f"{rel} 禁止调用 {dotted}")

                    # Process termination methods forbidden everywhere
                    if attr in FORBIDDEN_PROC_ATTRS:
                        self.fail(f"{rel} 禁止调用进程终止方法 .{attr}()")

                    # Global forbidden mutating attribute names
                    if attr in FORBIDDEN_MUTATING_ATTRS:
                        self.fail(f"{rel} 出现禁止的写/属性变更调用：{attr}")
                    if attr in FORBIDDEN_OS_ATTRS and dotted.startswith("os."):
                        self.fail(f"{rel} 禁止调用 {dotted}")

                    # shutil allowlist per module
                    if dotted.startswith("shutil."):
                        self.assertIn(dotted, ALLOWED_SHUTIL_CALLS_BY_MODULE.get(rel, set()), f"{rel} 禁止调用 {dotted}")

                    if attr == "rename":
                        self.assertEqual(rel, "repair_local.py")
                        self.assertEqual(ast.get_source_segment(source, node), "path.rename(backup)")
                    if rel == "quality_profiles.py" and attr == "replace":
                        self.assertEqual(ast.unparse(node), "dest.replace(file)")
                        self.assertTrue(any(isinstance(fn, ast.FunctionDef) and fn.name == "_mutate"
                                            and node in ast.walk(fn) for fn in tree.body))
                    # History can only publish a prepared replacement or clean up its own temp file.
                    if rel == "health_history.py" and attr in ("replace", "unlink") and dotted.startswith("tmp."):
                        self.assertIn(ast.unparse(node), ("tmp.replace(file)", "tmp.unlink()"))
                        self.assertTrue(any(isinstance(fn, ast.FunctionDef) and fn.name == "_write"
                                            and node in ast.walk(fn) for fn in tree.body))
                        continue
                    # Only backup/restore, recovery and fixed private stores create directories.
                    if attr == "mkdir" and isinstance(node.func, ast.Attribute):
                        self.assertIn(rel, ALLOWED_MKDIR_MODULES, f"{rel} 禁止调用 mkdir")
                        if rel == "validate.py":
                            self.assertEqual(ast.unparse(node), "base.mkdir(exist_ok=True)")
                            self.assertTrue(any(isinstance(fn, ast.FunctionDef) and fn.name == "private_folder"
                                                and node in ast.walk(fn) for fn in tree.body))

                    # The profile store has two unlink sites, both inside the dedicated mutation function.
                    if rel == "quality_profiles.py" and attr == "unlink":
                        self.assertIn(dotted, ("file.unlink", "dest.unlink"))
                        self.assertFalse(node.args or node.keywords)
                        self.assertTrue(any(isinstance(fn, ast.FunctionDef) and fn.name == "_mutate"
                                            and node in ast.walk(fn) for fn in tree.body))
                        continue
                    if attr in ("unlink", "rmdir"):
                        self.assertEqual(rel, ALLOWED_UNLINK_RMDIR_MODULE, f"{rel} 禁止调用 .{attr}()（唯一删除点为 cleaner.py）")

                    # open() / Path.open() allowlist and mode rules
                    is_open_call = (isinstance(node.func, ast.Name) and node.func.id == "open") or attr == "open"
                    if is_open_call:
                        # Check mode argument (positional index 1 or keyword mode)
                        mode_node = node.args[1] if len(node.args) >= 2 else None
                        for kw in node.keywords:
                            if kw.arg == "mode":
                                mode_node = kw.value
                        if rel == "report_writer.py":
                            # writer.py uses `mode = "w" if force else "x"` local variable.
                            self.assertIsNotNone(mode_node, "writer.py open 必须显式指定 mode")
                            if isinstance(mode_node, ast.Name):
                                self.assertEqual(mode_node.id, "mode")
                                self.assertIn('"w" if force else "x"', source.replace("'", '"'))
                            else:
                                self.assertIsInstance(mode_node, ast.Constant)
                                self.assertIn(mode_node.value, ("w", "x"))
                            continue

                        if isinstance(mode_node, ast.Constant) and isinstance(mode_node.value, str):
                            mode_str = mode_node.value
                        else:
                            self.fail(f"{rel} 的 open mode 必须是常量字符串字面量（禁止变量动态构造写模式）")

                        is_write_mode = any(ch in mode_str for ch in "wax+")
                        if rel == "health_history.py":
                            allowed = {("file.open", "rb"): "_read", ("file.open", "r+b"): "_lock",
                                       ("file.open", "x+b"): "_lock", ("tmp.open", "xb"): "_write"}
                            self.assertIn((dotted, mode_str), allowed)
                            self.assertTrue(any(isinstance(fn, ast.FunctionDef) and fn.name == allowed[dotted, mode_str]
                                                and node in ast.walk(fn) for fn in tree.body))
                            continue
                        if rel == "quality_profiles.py":
                            self.assertIn((dotted, mode_str), (("file.open", "rb"), ("dest.open", "xb")))
                            continue
                        if rel == "repair_local.py":
                            self.assertEqual(mode_str, "x")
                            self.assertEqual(dotted, "path.open")
                            continue
                        if is_write_mode and rel == "clean_restore.py":
                            self.assertEqual(mode_str, "xb", "restore must exclusively create missing files")
                            self.assertEqual(ast.get_source_segment(source, node.args[0]), "dest_file")
                            continue
                        if is_write_mode:
                            self.assertEqual(rel, "clean_backup.py", f"{rel} 禁止以写模式 {mode_str} 打开文件（仅 writer.py 与 backup.py 清单/审计文件可写）")
                            self.assertEqual(mode_str, "x", f"backup.py 仅允许排他 'x' 写入，不允许 {mode_str}")
                            first_arg_src = ast.get_source_segment(source, node.args[0]) if node.args else ""
                            self.assertTrue(
                                "manifest" in first_arg_src or "audit_log" in first_arg_src,
                                f"backup.py 写模式 open 仅允许 manifest.json / audit_log.json（当前首参：{first_arg_src}）",
                            )
                        else:
                            self.assertIn(mode_str, ("r", "rb", "rt"), f"{rel} open mode 非法：{mode_str}")
                            self.assertIn(rel, ALLOWED_READ_OPEN_MODULES, f"{rel} 禁止调用 open() 读取文件")

        # Parse layer must remain 100% pure (no I/O modules or calls).
        parse_banned_imports = {
            "os", "pathlib", "shutil", "subprocess", "io", "ctypes", "cffi", "winreg",
            "socket", "urllib", "http", "tempfile", "glob",
        }
        parse_banned_attrs = {
            "scandir", "listdir", "walk", "read_text", "read_bytes", "readlines",
            "write_text", "write_bytes", "stat", "lstat", "exists", "is_dir", "is_file",
            "mkdir", "unlink", "rmdir", "chmod", "utime", "system", "popen", "kill", "open",
        }
        parse_banned_names = {"open", "exec", "eval", "compile"}
        for pfile in sorted(SCRIPTS_DIR.glob("parse_*.py")):
            ptree = ast.parse(pfile.read_text(encoding="utf-8"), filename=str(pfile))
            for node in ast.walk(ptree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], parse_banned_imports, f"{pfile.name} 导入非纯函数库 {alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    self.assertNotIn((node.module or "").split(".")[0], parse_banned_imports, f"{pfile.name} from 导入非纯函数库 {node.module}")
                elif isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name):
                        self.assertNotIn(node.func.id, parse_banned_names, f"{pfile.name} 调用内置危险函数 {node.func.id}")
                    self.assertNotIn(_attr_name(node.func), parse_banned_attrs, f"{pfile.name} 调用非纯函数属性")

        # PowerShell inline scripts read-only audit (both _PS_SCRIPT and _PS_EVENTS_SCRIPT).
        sys.path.insert(0, str(SKILL_ROOT))
        from scripts.collect_win_cim import _PS_EVENTS_SCRIPT, _PS_SCRIPT, _PS_QUALITY_SCRIPT, _PS_PROCESS_SCRIPT
        from scripts.collect_monitor import _SENSOR_SCRIPT

        cmd_pat = re.compile(r"\b(?:Get|Set|New|Remove|Invoke|Select|Where|ConvertTo|Sort|ForEach|Out|Start|Stop|Write|Add|Clear|Restart|Enable|Disable)-[A-Za-z]+\b")
        for label, script in (("_PS_SCRIPT", _PS_SCRIPT), ("_PS_EVENTS_SCRIPT", _PS_EVENTS_SCRIPT), ("_PS_QUALITY_SCRIPT", _PS_QUALITY_SCRIPT),
                              ("_PS_PROCESS_SCRIPT", _PS_PROCESS_SCRIPT), ("_SENSOR_SCRIPT", _SENSOR_SCRIPT)):
            low_ps = script.lower()
            self.assertTrue(script.isascii(), f"{label} 必须为纯 ASCII")
            for token in FORBIDDEN_PS_TOKENS:
                self.assertNotIn(token, low_ps, f"{label} 包含禁用写/危险令牌：{token}")
            found_cmdlets = set(cmd_pat.findall(script))
            allowed = ALLOWED_PS_CMDLETS
            if label == "_SENSOR_SCRIPT":
                allowed = {"Get-CimInstance", "Where-Object", "Select-Object", "ConvertTo-Json", "Start-Sleep", "New-Object"}
                self.assertNotRegex(script, r"(?i)-ComputerName|-CimSession|Invoke-|Install-|Net\.")
            unexpected = found_cmdlets - allowed
            self.assertEqual(unexpected, set(), f"{label} 出现未白名单 PowerShell cmdlet：{unexpected}")

        # Report writer must not create parent directories or write side files.
        writer_src = (SCRIPTS_DIR / "report_writer.py").read_text(encoding="utf-8")
        self.assertNotIn("mkdir", writer_src)
        self.assertNotIn("os.scandir", writer_src)

    def test_skill_frontmatter_contract(self):
        skill_md = SKILL_ROOT / "SKILL.md"
        self.assertTrue(skill_md.exists(), "SKILL.md 尚未生成或路径不对")
        raw = skill_md.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "SKILL.md 不应带 UTF-8 BOM")
        text = raw.decode("utf-8")
        lines = text.splitlines()
        self.assertLess(len(lines), 150, "SKILL.md 正文+头部应控制在 150 行以内（薄指令）")
        self.assertTrue(lines[0].strip() == "---")
        end_idx = None
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                end_idx = i
                break
        self.assertIsNotNone(end_idx, "缺少 YAML frontmatter 结束分隔符")

        # Minimal YAML frontmatter parser (no external PyYAML dependency).
        fm_lines = lines[1:end_idx]
        data: dict = {}
        current_map: dict | None = None
        for line in fm_lines:
            if not line.strip() or line.strip().startswith("#"):
                continue
            if line.startswith("  ") and current_map is not None:
                k, _, v = line.strip().partition(":")
                self.assertNotIn(k.strip(), current_map, f"metadata 重复键：{k}")
                current_map[k.strip()] = v.strip().strip('"').strip("'")
            else:
                k, sep, v = line.partition(":")
                self.assertTrue(sep, f"无效 frontmatter 行：{line}")
                key = k.strip()
                self.assertNotIn(key, data, f"frontmatter 顶层重复键：{key}")
                if v.strip() == "":
                    data[key] = {}
                    current_map = data[key]
                else:
                    data[key] = v.strip().strip('"').strip("'")
                    current_map = None

        self.assertEqual(data.get("name"), "infinity-nikki-doctor")
        self.assertEqual(data.get("name"), SKILL_ROOT.name)
        self.assertLessEqual(len(data["name"]), 64)
        self.assertRegex(data["name"], r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
        desc = data.get("description", "")
        self.assertTrue(desc and isinstance(desc, str))
        self.assertLessEqual(len(desc), 300)

        meta = data.get("metadata")
        self.assertIsInstance(meta, dict)
        self.assertTrue(meta.get("display_name"))
        self.assertTrue(meta.get("display_description"))
        for v in meta.values():
            self.assertIsInstance(v, str)

    def test_no_bytecode_and_zero_write_e2e(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            copy_dir = base / "skill_copy"
            shutil.copytree(
                SKILL_ROOT,
                copy_dir,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
            before = snapshot_hashes(copy_dir)
            env = dict(os.environ)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"

            proc = subprocess.run(
                [sys.executable, "-B", str(copy_dir / "tests" / "fixture_cli.py")],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                cwd=str(base),  # Run from outside skill dir to verify cwd-independence.
                env=env,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertIn("可能原因", proc.stdout)
            self.assertIn("通用着色器缓存只读清单", proc.stdout)

            after = snapshot_hashes(copy_dir)
            self.assertEqual(before, after, "默认运行后 Skill 目录出现了新增或修改的文件")
            self.assertFalse(any(p.name == "__pycache__" for p in copy_dir.rglob("*")), "不应生成 __pycache__")


if __name__ == "__main__":
    unittest.main()
