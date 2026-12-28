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
         "performance": 0, "frames-en": 0, "monitor": 1, "wardrobe": 0, "retests": 0,
         "thermal": 0, "overlap-en": 0, "cases": 1, "sensors": 1, "maintenance": 0,
         "disconnect": 1, "latency-en": 0, "driver": 0, "power-loss": 0, "cache-targeted": 1, "cache-verify": 0}
CASES.update(dict.fromkeys(("notebook", "ping-fps", "ping-fps-en", "incidents", "versions", "share"), 0))
NEW_STANDALONE = {"repair-gpu", "repair-restored", "repair-restart-en", "quality-photo", "quality-wardrobe",
                  "quality-home", "quality-world", "quality-stable"}
CASES.update(dict.fromkeys(NEW_STANDALONE | {"screenshot"}, 0))
CASES["repair-gpu"] = 1
PERFORMANCE = {"performance", "frames-en", "monitor", "thermal", "overlap-en", "cases", "sensors", "notebook"}
NETWORK = {"maintenance", "disconnect", "latency-en", "ping-fps", "ping-fps-en"}
ENGLISH = {"repair-restart-en", "english", "frames-en", "overlap-en", "latency-en", "ping-fps-en"}
STANDALONE = NEW_STANDALONE | {"cache-only", "cache-targeted", "cache-verify", "cache-readonly", "restore", "quality-visuals", "quality-balanced", "quality-smooth"}
PRINT = ("screenshot", "repair-gpu", "repair-restart-en", "quality-stable", "P1", "P3", "cache-only", "quality-balanced", "result", "comparison", "system",
         "performance", "frames-en", "retests", "disconnect", "thermal", "cases", "cache-targeted", "latency-en",
         "versions", "incidents", "ping-fps", "notebook", "share")

# Record the actual writeText argument in the page and leave the OS clipboard untouched.
CAPTURE = """() => {
  window.copied = [];
  Object.defineProperty(navigator, 'clipboard', {
    configurable: true, value: {writeText: async text => window.copied.push(text)}
  });
}"""


def selected_text(page: Page) -> str:
    # Firefox on Windows exposes OS line endings even for LF-only DOM text.
    return page.evaluate("getSelection().toString()").replace("\r\n", "\n")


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
        assert selected_text(page) == text
    assert page.locator("#agent-plan .item-meta strong").all_text_contents() == statuses


def check_share(page: Page, js: bool) -> None:
    assert page.locator(".preview-community pre").is_visible()
    assert not page.locator(".preview-support pre").is_visible()
    texts = page.locator(".share pre").all_text_contents()
    assert len(texts) == 2 and "2026-" not in texts[0] and "2026-" in texts[1]
    assert all("执行 A" not in s and "CLEAN-" not in s and "关闭悬浮窗" in s for s in texts)
    page.locator(".preview-support summary").click()
    buttons = page.locator(".copy-summary").all()
    assert len(buttons) == 2
    if not js:
        assert all(not btn.is_visible() for btn in buttons)
        return
    for i, btn in enumerate(buttons):
        btn.click()
        assert page.evaluate("window.copied") == texts[:i+1]
    page.evaluate("Object.defineProperty(navigator, 'clipboard', {value:undefined}); true")
    for btn, text in zip(buttons, texts):
        btn.click()
        assert selected_text(page) == text


def check_guide(page: Page, js: bool, width: int, height: int) -> None:
    page.set_viewport_size({"width": width, "height": height})
    page.goto((ROOT / "infinity-nikki-doctor/assets/guide.html").as_uri())
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    if not js:
        assert page.locator("noscript h1").is_visible() and not page.locator("#app").is_visible()
        return
    def select(value):
        page.locator(f"label:has(input[value='{value}'])").first.click()
    def press(key="next"):
        page.locator("#" + key).click()
        assert page.evaluate("document.documentElement.scrollWidth") <= width
    press()
    assert page.locator("#status").inner_text()
    select("performance")
    press()
    select("home")
    press()
    page.locator("#datetime").fill("2099-11-21T08:30")
    press()
    assert page.locator("#datetime").is_visible() and page.locator("#status").inner_text()
    page.locator("#datetime").fill("2025-11-21T08:30")
    press()
    select("later")
    for rejected in ("UID: 123456789", r"C:\Users\Example", "执行 A1", "mail@example.com"):
        page.locator("#errorText").fill(rejected)
        press()
        assert page.locator("#errorText").is_visible() and page.locator("#status").inner_text()
    page.locator("#errorText").fill("0x887A0005")
    page.locator("#frequency").select_option("often")
    page.locator("#region").select_option("cn")
    page.locator("#fps").fill("5001")
    press()
    assert page.locator("#fps").is_visible() and page.locator("#status").inner_text()
    page.locator("#fps").fill("42.5")
    page.locator("#ping").fill("75")
    select("verify_files")
    press("lang")
    assert page.locator("#fps").input_value() == "42.5"
    assert page.locator("#frequency").input_value() == "often"
    press("lang")
    press()
    press("back")
    assert page.locator("input[value=later]").is_checked()
    select("spikes")
    press()
    msg = page.locator("#preview").text_content()
    assert all(word in msg for word in ("间歇性卡顿", "家园", "2025-11-21T08:30:00"))
    assert all(word in msg for word in ("0x887A0005", "经常", "国服", "42.5 FPS", "75 ms", "校验游戏文件"))
    assert "越玩越卡。" not in msg
    press()
    assert page.evaluate("window.copied") == [msg]
    for _ in range(4):
        press("back")
    select("high_latency")
    press()
    press("skip")
    press("skip")
    assert not page.locator("input:checked").count()
    assert not page.locator("#errorText").input_value()
    page.locator("#errorText").fill("0xC0000005")
    select("restart")
    press("skip")
    updated = page.locator("#preview").text_content()
    assert all(old not in updated for old in ("间歇性卡顿", "家园", "2025-11-21", "0xC0000005", "重启电脑", "0x887A0005"))
    press("reset")
    assert not page.locator("input:checked").count()
    press("lang")
    assert page.locator("html").get_attribute("lang") == "en"
    select("high_latency")
    press()
    press("skip")
    press("skip")
    press("skip")
    assert "High network latency" in page.locator("#preview").inner_text()
    page.evaluate("Object.defineProperty(navigator, 'clipboard', {value:undefined}); true")
    press()
    assert selected_text(page) == page.locator("#preview").text_content()
    press("reset")
    press("stop")
    assert "pause" in page.locator("#title").inner_text().lower()
    press("back")
    assert page.locator("#stop").is_visible()


def check_view(page: Page, case: str, js: bool, width: int, height: int, screenshot: bool) -> None:
    page.set_viewport_size({"width": width, "height": height})
    page.goto((SAMPLES / f"{case}.html").as_uri())
    assert page.locator("#player").is_visible() and not page.locator("#professional").is_visible()
    if case in ("incidents", "versions"):
        if screenshot:
            page.screenshot(path=ROOT / ".screenshots" / f"decision-{case}-{width}x{height}.png")
        assert not page.locator(".copy-phrase,.copy-summary,.plan-item").count()
        target = ".incidents li" if case == "incidents" else ".version-table tr"
        assert page.locator("#player " + target).count() >= 5
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        page.locator("label[for=mode-professional]").click()
        assert page.locator("#professional").is_visible()
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        return
    if case in ("ping-fps", "ping-fps-en"):
        assert page.locator("#player .paired-chart .trace-line").count() == 2
        assert page.locator("#player .paired-chart .trace-event").count() == 1
    if case == "notebook":
        assert "电池供电" in page.locator("#player .laptop").inner_text()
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
    if case == "repair-gpu":
        assert "X6Game-Win64-Shipping.exe" in page.locator("#analysis").inner_text()
        assert "执行全部 A 项" not in page.locator("#player").inner_text()
    if case == "repair-restored":
        assert "恢复" in page.locator("#analysis").inner_text()
    if case == "repair-restart-en":
        assert "restart" in page.locator("#analysis").inner_text().lower()
        assert "Action succeeded" not in page.locator("#player").inner_text()
        assert "Verify after restart" in page.locator("#agent-plan").inner_text()
    if case == "screenshot":
        assert "玩家截图" in page.locator("#player").text_content()
    if case == "result":
        assert "仅批准了 A1" in page.locator("#analysis").inner_text()
        assert "操作成功 1 · 已跳过 1" in page.locator(".result-note").inner_text()
        assert page.locator("#agent-plan .item-code").all_text_contents() == ["A1", "A2"]
        assert page.locator("#agent-plan .item-meta strong").all_text_contents() == ["操作成功", "已跳过"]
        if width < 760:
            assert "操作成功 1 · 已跳过 1" in page.locator(".plan-jumps").inner_text()
    if case == "cache-verify":
        owner = page.locator("#agent-plan")
        assert "共检查 27 项" in owner.inner_text()
        assert "确认恢复" not in owner.inner_text() and not owner.locator("button").count()
    if case == "support":
        assert page.locator("#manual-plan .support-draft pre").count()
    if case in ("performance", "frames-en"):
        assert page.locator("#player .trace-line").count() >= 2
        assert page.locator("#player .trace-event").count() >= 2
    if case == "retests":
        assert page.locator("#player .rounds li").count() == 3
    if screenshot and case in ("P1", "P3", "result", "cache", "cache-only", "quality-balanced", "comparison", "stability",
                                "performance", "frames-en", "retests", "monitor", "wardrobe", "disconnect", "thermal",
                                "cache-targeted", "cache-verify", "sensors", "cases", "power-loss", "latency-en",
                                "ping-fps", "ping-fps-en", "share", "notebook", "repair-gpu", "repair-restart-en", "screenshot", "quality-photo"):
        page.screenshot(path=ROOT / ".screenshots" / f"decision-{case}-{width}x{height}.png")

    if case in ("thermal", "sensors", "disconnect", "latency-en", "cache-targeted", "power-loss", "restore", "P3"):
        guide = page.locator("#player .step-map").first
        assert guide.is_visible() and guide.locator("li svg").count() == 3
        assert not guide.locator("a, button, image, use, foreignObject").count()
    if case in ("disconnect", "sensors"):
        assert page.locator(".phrase").all_text_contents() == ["执行 A1"]
    if case in ("cases", "maintenance", "driver"):
        wanted = {"cases": ["个人案例", "个人复测统计"], "maintenance": ["相关版本公告"], "driver": ["驱动厂商资料"]}
        for label in wanted[case]:
            summary = page.locator("#player .source-review summary", has_text=label)
            summary.click()
            assert summary.locator("..").locator(".body").is_visible()
        assert not page.locator("#player .source-review a").count()
    check_copy(page, case, js)
    if case == "share":
        check_share(page, js)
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
        if case not in ("monitor", "cases", "sensors"):
            assert page.locator("#professional .trace-line").count() >= 2
    if js and case not in STANDALONE | PERFORMANCE | NETWORK:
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
            assert not page.locator(".copy-phrase:visible,.copy-summary:visible").count()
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
    for name in CASES:
        html = (SAMPLES / f"{name}.html").read_text(encoding="utf-8")
        for retired in ("steamcommunity.com/", "公开案例", "Public cases", "社区高频", "Community frequent"):
            assert retired not in html, f"{name} still shows retired material: {retired}"
        if name == "empty":
            assert "证据不足，暂时无法排列可能原因" in html and 'class="rank-row"' not in html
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
                for width, height in (*SIZES, (320, 640), (768, 1024), (1024, 768), (1440, 900)):
                    check_guide(page, js, width, height)
                    assert not errors, errors
                print(f"{engine.name} JS={js} passed offline guide at six sizes", flush=True)
                for case in CASES:
                    for width, height in SIZES:
                        try:
                            capture = args.screenshots and engine.name == "chromium" and js
                            check_view(page, case, js, width, height, capture)
                            assert not errors, errors
                        except Exception as exc:
                            raise RuntimeError(f"{engine.name} JS={js} {case} {width}x{height}") from exc
                print(f"{engine.name} JS={js} passed {len(CASES) * len(SIZES)} views", flush=True)
                page.close()
                if engine.name == "chromium" and js:
                    # Print on a fresh desktop viewport after the mobile/clipboard tests.
                    page = browser.new_page(offline=True, viewport={"width":1366, "height":768}, reduced_motion="reduce")
                    page.set_default_timeout(15000)
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.on("request", lambda req: None if req.resource_type == "document" and
                            req.url.startswith("file:") else errors.append(req.url))
                    check_print(page)
                    assert not errors, errors
                    page.close()
            browser.close()


if __name__ == "__main__":
    main()
