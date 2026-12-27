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
        script = entry.read_text(encoding="ascii")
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
