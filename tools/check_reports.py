"""Optional offline browser checks for the simulated reports.

Run python -B tools/check_reports.py [--screenshots] with Python Playwright and
its Chromium and Firefox binaries installed. No package dependencies, network
access, host clipboard access, game probes or repair commands are needed.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from playwright.sync_api import Page, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "evidence" / "quality-review"
SIZES = ((1366, 768), (390, 844))
# Expected number of fresh Agent items to which the user can consent.
CASES = {"P1": 2, "P3": 2, "cache": 2, "english": 2, "still": 1, "improved": 1,
         "empty": 0, "result": 0, "support": 0, "cache-only": 1, "cache-readonly": 1, "restore": 1,
         "hang": 1, "loading": 0, "stability": 2, "system": 0, "software": 1, "network": 0,
         "quality-visuals": 0, "quality-balanced": 0, "quality-smooth": 0, "comparison": 2,
         "performance": 0, "frames-en": 0, "monitor": 1, "wardrobe": 0, "retests": 0}
PERFORMANCE = {"performance", "frames-en", "monitor"}
ENGLISH = {"english", "frames-en"}
STANDALONE = {"cache-only", "cache-readonly", "restore", "quality-visuals", "quality-balanced", "quality-smooth"}
PRINT = ("P1", "P3", "cache-only", "quality-balanced", "result", "comparison", "system",
         "performance", "frames-en", "retests")

# Record the actual writeText argument in the page and leave the OS clipboard untouched.
CAPTURE = """() => {
  window.copied = [];
  Object.defineProperty(navigator, 'clipboard', {
    configurable: true, value: {writeText: async text => window.copied.push(text)}
  });
}"""


def check_copy(page: Page, case: str, js: bool) -> None:
    count = CASES[case]
    verb = "Run" if case in ENGLISH else "执行"
    expected = [f"{verb} A{i}" for i in range(1, count + 1)]
    if count > 1:
        expected.insert(0, "Run all AI actions" if case == "english" else "执行全部 A 项")
    assert not page.locator("#manual-plan .copy-phrase").count()
    assert page.locator(".phrase").all_text_contents() == expected[:1]
    buttons = page.locator("#agent-plan .copy-phrase").all()
    assert len(buttons) == len(expected)
    if not js:
        assert all(not button.is_visible() for button in buttons)
        if count:
            assert page.locator(".phrase").is_visible()
        return
    assert page.evaluate("window.copied") == []
    if not expected:
        return
    statuses = page.locator("#agent-plan .item-meta strong").all_text_contents()
    for i, button in enumerate(buttons):
        button.click()
        assert page.evaluate("window.copied") == expected[:i + 1]
    # When browser permissions hide the API, the exact phrase must be selectable.
    page.evaluate("Object.defineProperty(navigator, 'clipboard', {value:undefined}); true")
    for button, text in zip(buttons, expected):
        button.click()
        assert page.evaluate("getSelection().toString()") == text
    assert page.locator("#agent-plan .item-meta strong").all_text_contents() == statuses


def check_view(page: Page, case: str, js: bool, width: int, height: int, screenshot: bool) -> None:
    page.set_viewport_size({"width": width, "height": height})
    page.goto((SAMPLES / f"{case}.html").as_uri())
    assert page.locator("#player").is_visible() and not page.locator("#professional").is_visible()
    assert page.locator("#player section").count() == 3
    if case not in ENGLISH:
        assert "AI 可以帮你做的" in page.locator("#agent-plan h2").inner_text()
        assert "需要你操作的" in page.locator("#manual-plan h2").inner_text()
    if case in STANDALONE:
        assert not page.locator("#triage, #actions, #top3, #evidence").count()
    first_screen = ["#analysis .cause", "#analysis .field"]
    if width < 760:
        first_screen += [".plan-jumps a:first-child", ".plan-jumps a:last-child"]
    else:
        for owner in ("agent", "manual"):
            section = f"#{owner}-plan"
            first_screen.append(section + (" .plan-item h3" if page.locator(section + " .plan-item").count()
                                           else " .empty-plan"))
    if CASES[case]:
        first_screen.append(".phrase")
    for selector in first_screen:
        box = page.locator(selector).first.bounding_box()
        assert box and 0 <= box["y"] < box["y"] + box["height"] <= height, (selector, box)
    if case == "result":
        assert "仅批准了 A1" in page.locator("#analysis").inner_text()
        assert "操作成功 1 · 已跳过 1" in page.locator(".result-note").inner_text()
        assert page.locator("#agent-plan .item-code").all_text_contents() == ["A1", "A2"]
        assert page.locator("#agent-plan .item-meta strong").all_text_contents() == ["操作成功", "已跳过"]
        if width < 760:
            assert "操作成功 1 · 已跳过 1" in page.locator(".plan-jumps").inner_text()
    if case == "support":
        assert page.locator("#manual-plan .support-draft pre").count()
    if case in ("performance", "frames-en"):
        assert page.locator("#player .trace-line").count() >= 2
        assert page.locator("#player .trace-event").count() >= 2
    if case == "retests":
        assert page.locator("#player .rounds li").count() == 3
    if screenshot and case in ("P1", "P3", "result", "cache", "cache-only", "quality-balanced", "comparison", "stability",
                                "performance", "frames-en", "retests", "monitor", "wardrobe"):
        page.screenshot(path=ROOT / ".screenshots" / f"decision-{case}-{width}x{height}.png")

    check_copy(page, case, js)
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    details = page.locator(".step-details").first
    if details.count():
        details.locator("summary").click()
        assert details.locator(".body").is_visible()
    page.locator("label[for=mode-professional]").click()
    assert not page.locator("#player").is_visible() and page.locator("#professional").is_visible()
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    if case in PERFORMANCE:
        assert not page.locator("#professional #top3, #professional #classification").count()
        if case != "monitor":
            assert page.locator("#professional .trace-line").count() >= 2
    if js and case not in STANDALONE | PERFORMANCE:
        page.locator("button[data-dim=gpu_crash]").click()
        page.locator("button[data-dim=all]").click()
        if case == "P1":
            page.locator(".tl-mark:visible").first.click()
            assert page.locator(".events-fold").get_attribute("open") is not None
    if js:
        opened = page.evaluate("""() => Array.from(document.querySelectorAll('#professional details:not([open])')).map(d => {
          d.open = true; d.dataset.opened = 'test'; return true;
        }).length""")
        assert page.evaluate("document.documentElement.scrollWidth") <= width, "expanded professional view overflow"
        if opened:
            page.evaluate("""() => document.querySelectorAll('[data-opened=test]').forEach(d => {
                d.open = false; delete d.dataset.opened;
            })""")
    page.locator("#mode-professional").focus()
    page.keyboard.press("ArrowLeft")
    assert page.locator("#player").is_visible() and not page.locator("#professional").is_visible()
    if details.count():
        assert details.locator(".body").is_visible()


def check_print(page: Page) -> None:
    for name in PRINT:
        page.goto((SAMPLES / f"{name}.html").as_uri())
        for mode in ("player", "professional"):
            page.locator(f"label[for=mode-{mode}]").click()
            before = page.locator("details[open]").count()
            page.emulate_media(media="print")
            assert page.locator(f"#{mode}").is_visible()
            assert not page.locator(".copy-phrase:visible").count()
            payload = page.pdf(format="A4", print_background=True)
            assert payload.startswith(b"%PDF-") and len(payload) > 15000
            assert page.locator("details[open]").count() == before
            page.emulate_media(media="screen")
    print(f"Chromium A4 passed {len(PRINT) * 2} views", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", action="store_true", help="Refresh selected desktop and mobile PNGs in .screenshots")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("The checks require assertions. Run without -O.")
    assert set(CASES) == {p.stem for p in SAMPLES.glob("*.html")}, "Sample list is out of sync"
    if args.screenshots:
        (ROOT / ".screenshots").mkdir(exist_ok=True)
    with sync_playwright() as pw:
        for engine in (pw.chromium, pw.firefox):
            browser = engine.launch()
            for js in (True, False):
                errors = []
                page = browser.new_page(offline=True, java_script_enabled=js, reduced_motion="reduce")
                page.set_default_timeout(5000)
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("request", lambda req: None if req.resource_type == "document" and
                        req.url.startswith("file:") else errors.append(req.url))
                if js:
                    page.add_init_script(f"({CAPTURE})()")
                for case in CASES:
                    for width, height in SIZES:
                        try:
                            capture = args.screenshots and engine.name == "chromium" and js
                            check_view(page, case, js, width, height, capture)
                            assert not errors, errors
                        except Exception as exc:
                            raise RuntimeError(f"{engine.name} JS={js} {case} {width}x{height}") from exc
                print(f"{engine.name} JS={js} passed {len(CASES) * len(SIZES)} views", flush=True)
                if engine.name == "chromium" and js:
                    check_print(page)
                    assert not errors, errors
                page.close()
            browser.close()


if __name__ == "__main__":
    main()
