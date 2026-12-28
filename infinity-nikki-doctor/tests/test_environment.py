"""Smoke-test the host's read-only environment check without network or installation."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest


@unittest.skipUnless(os.name == "nt", "Windows only")
class EnvironmentTests(unittest.TestCase):
    def test_current_runtime_and_no_runtime(self):
        entry = Path(__file__).resolve().parents[1] / "scripts" / "check_environment.ps1"
        ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        script = ("function Get-CimInstance { return @{ Version = '10.0' } }\n"
                  "& {\n" + entry.read_text(encoding="ascii") + "\n}")
        for search, expected in ((str(Path(sys.executable).parent), True), ("", False)):
            env = dict(os.environ)
            env["PATH"] = search
            result = subprocess.run([str(ps), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
                                    env=env, capture_output=True, timeout=25, check=True)
            info = json.loads(result.stdout.decode("utf-8-sig"))
            self.assertEqual(info["python_ok"], expected)
            self.assertEqual(info["mode"] == "conversation", not expected or not info["cim_ok"])
            if expected:
                self.assertTrue(Path(info["executable"]).samefile(sys.executable))
            else:
                self.assertIsNone(info["executable"])
                self.assertIn("python_missing", info["issues"])
                self.assertEqual(info["choices"], ["install_guide", "retry", "conversation"])

    def test_host_interpreter_does_not_require_path_or_a_new_install(self):
        entry = Path(__file__).resolve().parents[1] / "scripts" / "check_environment.ps1"
        ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        command = ("function Get-CimInstance { throw 'denied' }\n"
                   "& '" + str(entry).replace("'", "''") + "' -PythonPath '" + sys.executable.replace("'", "''") + "'")
        proc = subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-Command", command],
                              env=dict(os.environ, PATH=""), capture_output=True, timeout=25, check=True)
        info = json.loads(proc.stdout.decode("utf-8-sig"))
        self.assertTrue(info["python_ok"])
        self.assertTrue(Path(info["executable"]).samefile(sys.executable))
        self.assertEqual(info["issues"], ["cim_unavailable"])
        self.assertNotIn("install_guide", info["choices"])

    def test_player_explanation_has_no_local_paths_and_does_not_require_python(self):
        entry = Path(__file__).resolve().parents[1] / "scripts" / "check_environment.ps1"
        ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        command = ("function Get-CimInstance { throw 'denied' }\n"
                   "& '" + str(entry).replace("'", "''") + "' -Player")
        proc = subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-Command", command],
                              env=dict(os.environ, PATH=""), capture_output=True, timeout=25, check=True)
        message = proc.stdout.decode("utf-8-sig")
        for expected in ("Python 3.10", "python.org", "重新检测", "对话排查", "CIM"):
            self.assertIn(expected, message)
        self.assertNotIn(str(entry.parent), message)

    def test_older_runtime_is_distinguished_from_an_absent_one(self):
        entry = Path(__file__).resolve().parents[1] / "scripts" / "check_environment.ps1"
        ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        # Simulate an old interpreter at the process boundary.
        command = entry.read_text(encoding="ascii").replace(
            "$version = & $file", "$global:LASTEXITCODE = 0; $version = '3.9.7' #")
        command = command.replace("$cim = $false\ntry", "$cim = $false\nfunction Get-CimInstance { throw 'denied' }\ntry")
        proc = subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-Command", command],
                              env=dict(os.environ, PATH=str(Path(sys.executable).parent)),
                              capture_output=True, timeout=25, check=True)
        info = json.loads(proc.stdout.decode("utf-8-sig"))
        self.assertEqual(info["mode"], "conversation")
        self.assertEqual(info["issues"], ["python_old", "cim_unavailable"])
