"""Real I/O inside a temporary user folder. No game, real profile or hardware is accessed."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import quality_profiles as profiles
from scripts.quality_advice import quality_delivery
from scripts.report_decision import prepare_delivery
from scripts.report_html_report import render_html_report
from scripts.report_markdown_report import render_markdown_report
from scripts.validate import ValidationError
from test_quality_advice import HW


class ProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, LOCALAPPDATA=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.home = Path(tmp.name)
        self.path = self.home / "NikkiDoctor" / "QualityProfiles"
        self.photo = quality_delivery("visuals", hardware=HW, scenario="photo", resolution="2560x1440", vram_mb=12288, target_fps=60)
        self.world = quality_delivery("smooth", hardware=HW, scenario="world", resolution="1920x1080", vram_mb=12288, target_fps=90)

    def test_explicit_save_local_display_and_compare_are_scoped(self):
        self.assertEqual(profiles.list_profiles()["profiles"], [])
        with self.assertRaises(ValidationError):
            profiles.read_profile("丢失")
        self.assertFalse(self.path.exists())
        self.photo["unrelated"] = {"secret": "privatepath", "repair": "执行 A1"}
        profiles.save_profile("周末 拍照", self.photo)
        profiles.save_profile("World", self.world)
        data = profiles.read_profile("WORLD")
        self.assertEqual(data["schema"], "quality_profile.v1")
        self.assertEqual(data["settings"], self.world["quality_advice"]["settings"])
        self.assertEqual(len(profiles.list_profiles()["profiles"]), 2)
        for item in self.path.iterdir():
            self.assertNotIn("privatepath", item.read_text("utf8"))
            self.assertNotIn("执行 A1", item.read_text("utf8"))
            self.assertNotIn("周末", item.name)
        self.assertIn("重新评估", str(profiles.profile_view("World", current=self.photo)))
        with self.assertRaises(ValidationError):
            profiles.compare_profiles("World", "ｗＯＲＬＤ")
        for lang in ("zh-CN", "en"):
            rep = profiles.compare_profiles("周末 拍照", "world", lang=lang)
            with self.assertRaises(ValueError):
                prepare_delivery(rep, capabilities={"diagnostics": True})
            self.assertIn("Resolution" if lang == "en" else "分辨率", rep["comparison"]["versions"]["summary"])
            self.assertIn('class="profile-diff"', render_html_report(rep))
            for render in (render_html_report, render_markdown_report):
                output = render(rep)
                for name in ("周末 拍照", "World", "1440", "1920", "90 FPS"):
                    self.assertIn(name, output)
                self.assertNotIn("执行 A1", output)
                self.assertIn("Reassess" if lang=="en" else "重新评估", output)

    def test_preview_is_bound_to_action_old_value_and_new_setting(self):
        profiles.save_profile("拍照", self.photo)
        preview = profiles.save_profile("拍照", self.world)
        token = preview["confirm_token"]
        delete = profiles.delete_profile("拍照")["confirm_token"]
        self.assertEqual(preview["status"], "preview")
        self.assertEqual(profiles.read_profile("拍照")["scenario"], "photo")
        with self.assertRaises(ValidationError):
            profiles.save_profile("拍照", self.photo, confirmation=token)
        with self.assertRaises(ValidationError):
            profiles.delete_profile("拍照", confirmation=token)
        profiles.save_profile("拍照", self.world, confirmation=token)
        self.assertEqual(profiles.read_profile("拍照")["scenario"], "world")
        with self.assertRaises(ValidationError):
            profiles.delete_profile("拍照", confirmation=delete)
        latest = profiles.delete_profile("拍照")["confirm_token"]
        self.assertEqual(profiles.delete_profile("拍照", confirmation=latest)["status"], "deleted")
        with self.assertRaises(ValidationError):
            profiles.save_profile("拍照", self.photo, confirmation=token)
        self.assertFalse(list(self.path.iterdir()))

    def test_no_overwrite_if_replacement_fails(self):
        profiles.save_profile("A", self.photo)
        before = profiles.read_profile("A")
        token = profiles.save_profile("A", self.world)["confirm_token"]
        with patch.object(Path, "replace", side_effect=OSError), self.assertRaises(OSError):
            profiles.save_profile("A", self.world, confirmation=token)
        self.assertEqual(before, profiles.read_profile("A"))
        self.assertEqual(len(list(self.path.iterdir())), 1)

    def test_disk_failure_leaves_neither_partial_profile_nor_lost_settings(self):
        with patch("scripts.quality_profiles.os.fsync", side_effect=OSError), self.assertRaises(OSError):
            profiles.save_profile("A", self.photo)
        self.assertFalse(list(self.path.iterdir()))
        profiles.save_profile("A", self.photo)
        before = profiles.read_profile("A")
        token = profiles.save_profile("A", self.world)["confirm_token"]
        with patch("scripts.quality_profiles.os.fsync", side_effect=OSError), self.assertRaises(OSError):
            profiles.save_profile("A", self.world, confirmation=token)
        self.assertEqual(before, profiles.read_profile("A"))
        self.assertEqual(len(list(self.path.iterdir())), 1)

    def test_confirmation_bound_to_folder_even_for_identical_contents(self):
        profiles.save_profile("A", self.photo)
        token = profiles.delete_profile("A")["confirm_token"]
        first, = self.path.iterdir()
        other = self.home / "other"
        folder = other / "NikkiDoctor" / "QualityProfiles"
        folder.mkdir(parents=True)
        second = folder / first.name
        second.write_bytes(first.read_bytes())
        with patch.dict(os.environ, LOCALAPPDATA=str(other)), self.assertRaises(ValidationError):
            profiles.delete_profile("A", confirmation=token)
        self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_current_context_only_on_valid_explicit_request(self):
        profiles.save_profile("A", self.photo)
        with patch("scripts.collect_win_cim.collect_quality_hardware", return_value=HW) as hw, \
                patch("scripts.collect_game_config.inspect_quality_settings", return_value={}) as config, \
                redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()):
            self.assertEqual(profiles.main(["show", "A"]), 0)
            for args in (["show", "A", "--resolution", "1920x1080"], ["show", "B", "--check-current"],
                         ["compare", "A", "a", "--check-current"], ["show", "A", "--check-current", "--resolution", "bad"]):
                self.assertEqual(profiles.main(args), 2)
            hw.assert_not_called()
            config.assert_not_called()
            self.assertEqual(profiles.main(["show", "A", "--check-current", "--resolution", "1920x1080"]), 0)
            self.assertIn("重新评估", out.getvalue())
            hw.assert_called_once()
            config.assert_called_once()

    def test_reject_unsafe_names_inputs_and_hardlinks(self):
        for name in ("", r"..\name", "a/b", "user@email.com", "UID45678", "执行 A1", "abc\nxyz", "a"*33):
            with self.assertRaises(ValidationError):
                profiles.save_profile(name, self.photo)
        for malformed in (None, {}, dict(self.photo, redaction={"applied":False}), dict(self.photo, mode="repair")):
            with self.assertRaises(ValidationError):
                profiles.save_profile("A", malformed)
        self.assertFalse(self.path.exists())
        profiles.save_profile("A", self.photo)
        file, = self.path.iterdir()
        other = self.home / "private.bin"
        os.link(file, other)
        for fn in (profiles.read_profile, profiles.delete_profile):
            with self.assertRaises(ValidationError):
                fn("A")
        self.assertEqual(profiles.list_profiles()["skipped"], 1)
        self.assertTrue(other.exists())
        other.unlink()
        file.write_text('{"schema":"quality_profile.v1","name":"A","name":"B"}')
        with self.assertRaises(ValidationError):
            profiles.save_profile("A", self.photo)
        file.write_bytes(b"x" * 8193)
        self.assertEqual(profiles.list_profiles()["skipped"], 1)

    def test_command_line_uses_report_from_stdin_and_writes_only_selected_export(self):
        def invoke(args, report=None):
            out, error = StringIO(), StringIO()
            with patch("sys.stdin", StringIO(json.dumps(report))), redirect_stdout(out), redirect_stderr(error):
                self.assertEqual(profiles.main(args), 0, error.getvalue())
            return json.loads(out.getvalue())
        invoke(["save", "A"], self.photo)
        invoke(["save", "B"], self.world)
        self.assertEqual(invoke(["show", "a"])["name"], "A")
        self.assertEqual(len(invoke(["list"])["profiles"]), 2)
        target = self.home / "compare.html"
        invoke(["compare", "A", "B", "--output", str(target)])
        self.assertIn("画质方案对比", target.read_text("utf8"))
        self.assertEqual(invoke(["delete", "A"])["status"], "preview")
