"""Subprocess harness for diagnostic CLI tests. Never shipped with the Skill."""
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
from unittest.mock import patch


def run():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from scripts import collect_storage_path as storage
    from scripts import collect_win_cim as windows
    from scripts import collect_runtime_libs as libs

    entry = root / "scripts" / "run_diagnosis.py"
    blocks = json.loads((root / "tests" / "sample_cim_normal.json").read_text("utf-8"))
    original = storage.discover_game_path
    def discovery(explicit_path, **options):
        if explicit_path:
            return original(explicit_path=explicit_path, **options)
        return {"found": False, "source": "none", "install_dir": None, "steam_libraries": [], "notes": []}

    with tempfile.TemporaryDirectory() as folder, \
            patch.dict(os.environ, {"LOCALAPPDATA": folder, "PROGRAMDATA": folder}), \
            patch.object(storage, "collect_steam_libraries", return_value=[]), \
            patch.object(storage, "discover_game_path", side_effect=discovery), \
            patch.object(windows, "collect_raw_cim", return_value={"ok": True, "blocks": blocks, "block_errors": {}}), \
            patch.object(windows, "collect_crash_events", return_value={"ok": True, "events": []}), \
            patch.object(windows, "run_powershell_script", side_effect=AssertionError("Unexpected external probe")), \
            patch.object(libs, "build_runtime_report", return_value={"available": False}):
        runpy.run_path(str(entry), run_name="__main__")


if __name__ == "__main__":
    run()
