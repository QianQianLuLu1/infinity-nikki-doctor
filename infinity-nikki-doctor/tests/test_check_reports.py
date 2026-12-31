"""Exercise the browser check entry point without installing or starting browsers."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch


TOOLS = Path(__file__).resolve().parents[2] / "tools"
with patch.object(sys, "path", [str(TOOLS), *sys.path]):
    import check_reports as checks
    import render_samples


class BrowserCommandTests(unittest.TestCase):
    def test_no_arguments_only_show_usage(self):
        with patch.object(checks, "run_suite") as suite, patch.object(checks, "run_quick") as quick, \
                redirect_stdout(StringIO()) as output:
            checks.main([])
        self.assertIn("--quick", output.getvalue())
        self.assertIn("--full", output.getvalue())
        suite.assert_not_called()
        quick.assert_not_called()

    def test_reject_bad_names_and_conflicting_modes_before_launch(self):
        with patch.object(checks, "run_suite") as suite, patch.object(checks, "run_quick") as quick:
            for args in ("--quick", "--quick P1 unknown", "--quick p1", "--quick P1.html", "--quick ../guide",
                         "--quick guide --full", "--quick P1 --motion-only", "--full --motion-only",
                         "--screenshots", "--full-motion", "--motion-only --screenshots",
                         "--quick P1 --full-motion", "--quick guide --screenshots", "--ful"):
                with self.subTest(args=args), redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
                    checks.main(args.split())
                self.assertEqual(error.exception.code, 2)
        suite.assert_not_called()
        quick.assert_not_called()

    def test_explicit_suite_modes(self):
        for args, flags in (("--full", (True, False, False, False)),
                            ("--full --screenshots --full-motion", (True, False, True, True)),
                            ("--motion-only", (False, True, False, False))):
            with self.subTest(args=args), patch.object(checks, "run_suite") as suite:
                checks.main(args.split())
                suite.assert_called_once()
                options = suite.call_args.args[0]
                self.assertEqual((options.full, options.motion_only, options.screenshots, options.full_motion), flags)

    def test_quick_deduplicates_in_requested_order(self):
        with patch.object(checks, "run_quick") as quick:
            checks.main(["--quick", "P1", "guide", "P1", "cache-only"])
            quick.assert_called_once_with(["P1", "guide", "cache-only"])

    def test_quick_only_renders_the_requested_sample_and_removes_it(self):
        api = MagicMock()
        visited = []

        def view(page, case, js, width, height, screenshot, *, path):
            self.assertEqual((case, js, screenshot), ("cache-only", True, False))
            self.assertEqual([p.name for p in path.parent.iterdir()], ["cache-only.html"])
            self.assertNotEqual(path.parent, checks.SAMPLES)
            self.assertIn("演示样例", path.read_text(encoding="utf-8"))
            visited.append((path, width, height))

        with patch.dict(sys.modules, {"playwright.sync_api": api}), redirect_stdout(StringIO()), \
                patch.object(render_samples, "diagnose", side_effect=AssertionError("Unrelated diagnosis")), \
                patch.object(checks, "check_view", side_effect=view):
            checks.main(["--quick", "cache-only"])
        self.assertEqual([(w, h) for _, w, h in visited], list(checks.SIZES))
        self.assertFalse(visited[0][0].parent.exists())
        pw = api.sync_playwright.return_value.__enter__.return_value
        pw.chromium.launch.assert_called_once_with()
        pw.firefox.launch.assert_not_called()

    def test_temp_directory_removed_on_failure(self):
        with patch.dict(sys.modules, {"playwright.sync_api": MagicMock()}), \
                patch.object(checks, "render_selected") as render, \
                patch.object(checks, "check_guide", side_effect=AssertionError("Layout failed")) as guide:
            with self.assertRaisesRegex(RuntimeError, "guide 1366x768"):
                checks.main(["--quick", "guide"])
        folder = render.call_args.args[0]
        self.assertEqual(guide.call_args.kwargs["path"], folder / "guide.html")
        self.assertFalse(folder.exists())


if __name__ == "__main__":
    unittest.main()
