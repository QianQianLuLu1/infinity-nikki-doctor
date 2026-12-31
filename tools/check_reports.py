"""Optional offline browser checks for simulated reports and the guide.

Choose --quick P1 cache-only, --quick guide, --motion-only or --full.
Only browser runs require Python Playwright and the selected browser binaries.
No network access, host clipboard access, game probes or repair commands are needed.
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.sync_api import Browser, Locator, Page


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
M9_CASES = {"packet-loss", "packet-loss-en", "quality-profiles", "scene-resources", "scene-studio", "feedback"}
READ_ONLY = {"quality-trial", "quality-trial-en", "update-check", "update-check-en", "health-history", "health-history-en"}
PREVIEWS = {"cache", "cache-only", "cache-targeted", "cache-readonly", "restore", "repair-gpu"}
CURRENT = READ_ONLY | {"repair-recovery", "next-visit"}
CASES.update(dict.fromkeys(sorted(M9_CASES | CURRENT), 0))
NEW_STANDALONE = {"repair-gpu", "repair-restored", "repair-restart-en", "quality-photo", "quality-wardrobe",
                  "quality-home", "quality-world", "quality-stable"}
CASES.update(dict.fromkeys(NEW_STANDALONE | {"screenshot"}, 0))
CASES["repair-gpu"] = 1
PERFORMANCE = {"performance", "frames-en", "monitor", "thermal", "overlap-en", "cases", "sensors", "notebook"}
NETWORK = {"maintenance", "disconnect", "latency-en", "ping-fps", "ping-fps-en", "packet-loss", "packet-loss-en"}
ENGLISH = {"quality-trial-en", "update-check-en", "health-history-en", "repair-restart-en", "english", "frames-en", "overlap-en", "latency-en", "ping-fps-en", "packet-loss-en"}
STANDALONE = NEW_STANDALONE | CURRENT | {"cache-only", "cache-targeted", "cache-verify", "cache-readonly", "restore", "quality-visuals", "quality-balanced", "quality-smooth"}
PRINT = ("screenshot", "repair-gpu", "repair-restart-en", "quality-stable", "P1", "P3", "cache-only", "quality-balanced", "result", "comparison", "system",
         "performance", "frames-en", "retests", "disconnect", "thermal", "cases", "cache-targeted", "latency-en",
         "versions", "incidents", "ping-fps", "notebook", "share", *sorted(M9_CASES | CURRENT))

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


def offline_page(browser: Browser, errors: list[str], *, js=True, motion="reduce", touch=False) -> Page:
    width, height = SIZES[1] if touch else SIZES[0]
    page = browser.new_page(offline=True, java_script_enabled=js, reduced_motion=motion, has_touch=touch,
                            viewport={"width": width, "height": height}, timezone_id="Asia/Shanghai")
    page.set_default_timeout(5000)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda req: None if req.resource_type == "document" and
            req.url.startswith("file:") else errors.append(req.url))
    if js:
        page.add_init_script(f"({CAPTURE})()")
    return page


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


def fill_retest(page: Page, review) -> None:
    page.locator(".rt-options input[value=rt_off]").check()
    page.locator(".rt-more summary").click()
    page.locator(".rt-options input[value=driver]").check()
    page.locator("#rt-scene").select_option("teleport")
    page.locator("#rt-same").select_option("yes")
    page.locator("#rt-result").select_option("recurred")
    page.locator("#rt-version").fill("UID:123456789")
    review()
    assert page.locator(".rt-warning").inner_text()
    page.locator("#rt-version").fill("3.0.1")
    page.locator("#rt-start").fill("2099-12-21T18:15")
    review()
    assert page.locator(".rt-warning").inner_text()
    page.locator("#rt-start").fill("2025-12-21T18:15")
    page.locator("#rt-minutes").fill("0")
    page.locator("#rt-runs").fill("2")
    review()
    assert page.locator(".rt-warning").inner_text()
    page.locator("#rt-minutes").fill("30")
    review()


def check_retest(page: Page, js: bool, en: bool) -> None:
    page.locator(".retest-card>summary").click()
    if not js:
        assert ("Copy into chat" if en else "可复制到对话") in page.locator("#retest-editor").inner_text()
        return
    review = page.locator(".rt-review").click
    fill_retest(page, review)
    preview = page.locator(".rt-preview")
    # WebKit can omit clipped lines from innerText until the preview expands.
    settled(page)
    message = preview.inner_text()
    for piece in ("3.0.1", "2025-12-21T18:15:00+08:00", "Multiple changes" if en else "多项改动"):
        assert piece in message
    page.locator(".rt-copy").click()
    assert page.evaluate("window.copied") == [message]
    page.locator("#rt-runs").fill("3")
    assert not preview.is_visible() and not page.locator(".rt-copy").is_visible()
    review()
    page.evaluate("Object.defineProperty(navigator, 'clipboard', {value:undefined}); true")
    page.locator(".rt-copy").click()
    assert selected_text(page) == preview.text_content() and preview.text_content() != message
    page.locator(".rt-clear").click()
    assert not page.locator(".rt-form :checked[type=checkbox]").count() and not preview.is_visible()
    assert not page.locator("#rt-version").input_value()
    page.locator("#rt-result").select_option("not_tested")
    assert not page.locator("#rt-start").is_visible()
    review()
    settled(page)
    assert ("progress note" if en else "只记录当前进度") in preview.inner_text()
    page.locator(".retest-card>summary").click()


def check_about(page: Page, en: bool, width: int) -> None:
    """Check text, grid, tap targets and rendered brand artwork, including without JS."""
    result = page.locator("footer + .nikki-about:last-child").evaluate("""section => {
      const links = [...section.querySelectorAll('a')];
      const icons = links.map(a => a.querySelector('svg'));
      const shapes = icons.map(svg => [...svg.querySelectorAll('path,rect')]);
      const douyin = shapes[0];
      const footer = section.previousElementSibling.getBoundingClientRect();
      const box = section.getBoundingClientRect();
      return {
        title: section.querySelector('h2').innerText,
        labels: links.map(a => a.innerText),
        positions: links.map((a, i) => {
          // The label is a text node in reports and a localized span in the guide.
          const range = document.createRange();
          range.selectNodeContents([...a.childNodes].find(node => node.textContent === a.innerText));
          const text = range.getBoundingClientRect();
          const icon = icons[i].getBoundingClientRect();
          return {icon: icon.left, text: text.left, gap: text.left - icon.right};
        }),
        viewBoxes: icons.slice(0, 3).map(svg => svg.getAttribute('viewBox')),
        backgrounds: icons.map(svg => getComputedStyle(svg).backgroundColor),
        shapes: shapes.map(nodes => nodes.map(node => node.localName)),
        layered: new Set(douyin.map(p => p.getAttribute('d'))).size === 1 &&
          new Set(douyin.map(p => {
            const r = p.getBoundingClientRect();
            return [r.x, r.y].join(',');
          })).size === 3,
        paints: matchMedia('(forced-colors: active)').matches ? null : shapes.flat().map(node => {
          const style = getComputedStyle(node);
          if (!node.getBoundingClientRect().width || style.visibility !== 'visible' || style.opacity === '0')
            return 'hidden';
          return [style.fill, style.stroke];
        }),
        rows: [...new Set(links.map(a => a.offsetTop))].length,
        columns: [...new Set(links.map(a => a.offsetLeft))].length,
        aligned: box.top >= footer.bottom && Math.abs(box.left - footer.left) < 1 &&
          Math.abs(box.right - footer.right) < 1 && box.left >= 0 && box.right <= innerWidth,
        fits: links.every(a => {
          const svg = a.querySelector('svg');
          const size = svg.getBoundingClientRect();
          return size.width === (innerWidth <= 600 ? 24 : 26) && size.height === size.width &&
            getComputedStyle(svg).borderRadius === '6px' &&
            svg.getBBox().width > 0 && a.offsetHeight >= 44 && a.offsetHeight <= 50 &&
            a.scrollWidth <= a.clientWidth;
        })
      };
    }""")
    labels = ["Douyin", "Xiaohongshu", "Bilibili", "Xianyu"] if en else ["抖音", "小红书", "哔哩哔哩", "闲鱼"]
    assert result["title"] == ("About" if en else "关于") and result["labels"] == labels, result
    assert result["viewBoxes"] == ["0 0 24 24"] * 3 and result["layered"], result
    assert result["shapes"] == [["path"] * 3, ["path"], ["path"], ["rect", "path"]], result
    if result["paints"] is not None:  # Forced colors can replace the brand palette.
        assert result["backgrounds"] == [
            "rgb(22, 34, 56)", "rgb(255, 36, 66)", "rgb(251, 114, 153)", "rgb(255, 225, 0)"
        ], result
        fills = ["37, 244, 238", "254, 44, 85", "255, 255, 255", "255, 255, 255", "255, 255, 255", "255, 225, 0"]
        assert result["paints"] == [[f"rgb({rgb})", "none"] for rgb in fills] + [["none", "rgb(23, 23, 23)"]], result
    assert (result["rows"], result["columns"]) == ((2, 2) if width <= 600 else (1, 4)), result
    positions = result["positions"]
    assert all(p["gap"] >= 7.5 for p in positions), (page.url, width, positions)
    if width <= 600:
        for top, bottom in zip(positions[:2], positions[2:]):
            assert all(abs(top[key] - bottom[key]) < 1 for key in ("icon", "text")), (page.url, width, positions)
    assert result["aligned"] and result["fits"], (page.url, width, result)


def check_about_clicks(browser: Browser) -> None:
    """Intercept every network request in a separate context, including new tabs."""
    with browser.new_context(has_touch=True, service_workers="block", reduced_motion="reduce") as context:
        context.set_default_timeout(5000)
        requests = []

        def intercept(route):
            req = route.request
            if req.url.startswith("file:"):
                return route.continue_()
            requests.append((req.url, req.resource_type, req.headers.get("referer")))
            route.fulfill(content_type="text/html", body="<!doctype html><title>Local test</title>")

        context.route("**/*", intercept)
        page = context.new_page()
        for path, touch in ((SAMPLES / "P1.html", False), (ROOT / "infinity-nikki-doctor/assets/guide.html", True)):
            width, height = SIZES[1] if touch else SIZES[0]
            page.set_viewport_size({"width": width, "height": height})
            page.goto(path.as_uri())
            assert not requests
            links = page.locator(".nikki-about a")
            assert links.count() == 4
            for i, link in enumerate(links.all()):
                url = link.get_attribute("href")
                assert link.get_attribute("target") == "_blank"
                assert link.get_attribute("rel") == "noopener noreferrer"
                with context.expect_page() as opened:
                    if touch:
                        link.locator("svg").tap()
                    elif i == 0:
                        link.press("Enter")
                    else:
                        link.click()
                tab = opened.value
                tab.wait_for_load_state("domcontentloaded")
                assert tab.url == url and tab.title() == "Local test" and page.url == path.as_uri()
                assert tab.evaluate("window.opener === null && document.referrer === ''")
                assert requests == [(url, "document", None)], requests
                tab.close()
                requests.clear()


def check_trial_metadata(page: Page, press, select) -> None:
    """Exercise optional inputs once per browser, starting at the Chinese trial preview."""
    press("back")
    for name, invalid in (("beforeDuration", "-1"), ("afterDuration", "86400.001"),
                          ("beforeDuration", "1.0001"), ("beforeSamples", "0"),
                          ("afterSamples", "250001"), ("beforeSamples", "1.5")):
        field = page.locator("#q-" + name)
        field.fill(invalid)
        press()
        assert page.locator("#status").inner_text()
        assert field.evaluate("""el => el === document.activeElement &&
            el.getAttribute('aria-invalid') === 'true' && el.getAttribute('aria-describedby') === 'status'""")
        field.fill("")
        assert not page.locator("[aria-invalid]").count()
    page.locator("#q-beforeSource").select_option("game")
    page.locator("#q-beforeDuration").fill("0")
    page.locator("#q-beforeSamples").fill("1")
    press()
    note = page.locator("#preview").text_content()
    assert "来源 游戏内读数 · 时长 0 秒 · 样本数 1" in note
    assert "来源 未填 · 时长 未填 · 样本数 未填" in note
    assert "前后读数来源不同" not in note
    press("back")
    assert page.locator("#q-beforeDuration").input_value() == "0"
    page.locator("#q-beforeDuration").fill("10.125")
    page.locator("#q-afterSource").select_option("presentmon")
    page.locator("#q-afterDuration").fill("86400")
    page.locator("#q-afterSamples").fill("250000")
    press()
    assert "前后读数来源不同" in page.locator("#preview").text_content()
    press("lang")
    note = page.locator("#preview").text_content()
    assert all(text in note for text in ("Source In-game readings · Duration 10.125 s · Samples 1",
                                         "Source PresentMon · Duration 86400 s · Samples 250000",
                                         "sources differ", "sample counts alone are insufficient", "50 → 60 FPS"))
    press()
    assert page.evaluate("window.copied.splice(0)") == [note]
    press("back")
    assert page.locator("#q-afterSource").input_value() == "presentmon"
    press("lang")
    press("reset")
    press("start-quality")
    select("trial")
    fields = page.locator(".trial-side input, .trial-side select")
    assert fields.count() == 10 and fields.evaluate_all("els => els.every(el => !el.value)")


def check_guide(page: Page, js: bool, width: int, height: int, *, path: Path | None = None) -> None:
    page.set_viewport_size({"width": width, "height": height})
    page.goto((path or ROOT / "infinity-nikki-doctor/assets/guide.html").as_uri())
    check_about(page, False, width)
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    if not js:
        assert page.locator("noscript h1").is_visible() and not page.locator("#app").is_visible()
        fallback = page.locator("noscript").inner_text()
        assert all(token in fallback for token in ("画质", "缓存", "复测", "Retest", "更新体检", "健康档案", "VRAM",
                                                   "调整前", "调整后", "样本数", "Before", "After", "duration", "samples"))
        return
    def select(value):
        page.locator(f"label:has(input[value='{value}'])").first.click()
    def press(key="next"):
        page.locator("#" + key).click()
        assert page.evaluate("document.documentElement.scrollWidth") <= width
    assert page.locator(".entry:visible").count() == 6
    press("start-update")
    page.locator("#update-version").fill("3.1 UID")
    press()
    assert page.locator("#status").inner_text()
    assert page.locator("#update-version").evaluate("""el => el === document.activeElement &&
        el.getAttribute('aria-invalid') === 'true' && el.getAttribute('aria-describedby') === 'status'""")
    page.locator("#update-version").fill("3.0.1")
    assert not page.locator("[aria-invalid]").count()
    select("global")
    press()
    assert all(key in page.locator("#preview").inner_text() for key in ("3.0.1", "只读", "国际服"))
    press("lang")
    check_about(page, True, width)
    assert "read-only update" in page.locator("#preview").inner_text()
    press("reset")
    press("start-history")
    assert "12 months" in page.locator("#hint").inner_text()
    for action, expected in (("show", "Leave it off"), ("enable", "wait for confirmation"),
                             ("pause", "pause health history"), ("resume", "resume local history"),
                             ("clear", "separate confirmation"), ("skip", "Do not read or save")):
        select(action)
        press()
        assert expected in page.locator("#preview").inner_text()
        press("back")
    press("reset")
    press("start-retest")
    select("recovery")
    press()
    assert "preview recovery" in page.locator("#preview").inner_text()
    press("back")
    select("progress")
    press()
    assert "Do not repeat" in page.locator("#preview").inner_text()
    press("reset")
    press("start-quality")
    select("trial")
    page.locator("#q-beforeFPS").fill("50")
    press()
    assert page.locator("#status").inner_text()
    page.locator("#q-afterFPS").fill("60")
    page.locator("#q-beforeVRAM").fill("999999")
    page.locator("#q-afterVRAM").fill("5700")
    press()
    assert page.locator("#status").inner_text()
    page.locator("#q-beforeVRAM").fill("6600")
    page.locator("#q-conditions").select_option("same")
    page.locator("#q-change").select_option("texture")
    press()
    assert all(key in page.locator("#preview").inner_text() for key in ("50 → 60 FPS", "6600 → 5700 MB", "Same scene"))
    press("lang")
    assert "单次读数只并列展示" in page.locator("#preview").inner_text()
    if width == SIZES[1][0]:
        check_trial_metadata(page, press, select)
    press("reset")
    press("start-quality")
    page.locator("#q-scene").select_option("photo")
    page.locator("#q-goal").select_option("visuals")
    page.locator("#q-resolution").fill("1920x25")
    press()
    assert page.locator("#status").inner_text()
    page.locator("#q-resolution").fill("2560 × 1440")
    page.locator("#q-fps").fill("60")
    press()
    assert all(piece in page.locator("#preview").inner_text() for piece in ("2560×1440", "60 FPS", "拍照"))
    press("back")
    select("compare")
    page.locator("#q-first").fill("UID12345678")
    page.locator("#q-second").fill("晨间拍照")
    press()
    assert page.locator("#status").inner_text()
    page.locator("#q-first").fill("晨间拍照")
    press()
    assert page.locator("#status").inner_text()
    page.locator("#q-first").fill("周末跑图")
    press("lang")
    press()
    msg = page.locator("#preview").text_content()
    assert all(word in msg for word in ("compare", "晨间拍照", "周末跑图")) and "1440" not in msg
    press()
    assert page.evaluate("window.copied") == [msg]
    if width == SIZES[0][0]:
        for action, expected in (("list", "list my locally saved"), ("show", "show my graphics"),
                                 ("save", "confirmation before saving"), ("delete", "separate confirmation")):
            press("back")
            select(action)
            press()
            preview = page.locator("#preview").text_content()
            assert expected in preview and "晨间拍照" not in preview
            assert ("周末跑图" in preview) == (action != "list")
    press("reset")
    press("start-cache")
    if width == SIZES[0][0]:
        for action, expected in (("view", "Leave all files unchanged"), ("clean", "backup and risks")):
            select(action)
            press()
            assert expected in page.locator("#preview").text_content()
            press("back")
    select("restore")
    press()
    msg = page.locator("#preview").text_content()
    assert "restoration" in msg and "confirmation" in msg and "晨间拍照" not in msg
    press("back")
    select("verify")
    press("lang")
    press()
    assert "不恢复文件" in page.locator("#preview").inner_text()
    press("reset")
    press("start-retest")
    fill_retest(page, press)
    note = page.locator("#preview").text_content()
    assert all(token in note for token in ("多项改动", "2025-12-21T18:15:00+08:00", "仍然复现"))
    press("back")
    press("lang")
    assert page.locator(".rt-options input[value=driver]").is_visible()
    page.locator("#rt-result").select_option("not_tested")
    press()
    note = page.locator("#preview").text_content()
    assert "Not retested" in note and "2025-" not in note
    press("reset")
    press("lang")
    press("start-retest")
    assert not page.locator("#rt-start").input_value()
    press("back")
    assert page.locator(".entry:visible").count() == 6
    page.evaluate("window.copied = []")
    press("start-diagnosis")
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
    page.locator("#gameVersion").fill("3.0 UID 123")
    press()
    assert page.locator("#gameVersion").is_visible() and page.locator("#status").inner_text()
    page.locator("#gameVersion").fill("3.0.1")
    page.locator("#frequency").select_option("often")
    page.locator("#region").select_option("cn")
    page.locator("#fps").fill("5001")
    press()
    assert page.locator("#fps").is_visible() and page.locator("#status").inner_text()
    page.locator("#fps").fill("42.5")
    page.locator("#ping").fill("75")
    page.locator("#loss").fill("100.01")
    press()
    assert page.locator("#loss").is_visible() and page.locator("#status").inner_text()
    page.locator("#loss").fill("0")
    select("verify_files")
    press("lang")
    assert page.locator("#fps").input_value() == "42.5"
    assert page.locator("#gameVersion").input_value() == "3.0.1"
    assert page.locator("#frequency").input_value() == "often"
    press("lang")
    press()
    press("back")
    assert page.locator("input[value=later]").is_checked()
    select("spikes")
    press()
    msg = page.locator("#preview").text_content()
    assert all(word in msg for word in ("间歇性卡顿", "家园", "2025-11-21T08:30:00", "游戏版本　3.0.1"))
    assert all(word in msg for word in ("0x887A0005", "经常", "国服", "42.5 FPS", "75 ms", "丢包率 0%", "校验游戏文件"))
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
    assert not page.locator("#gameVersion").input_value()
    page.locator("#errorText").fill("0xC0000005")
    select("restart")
    press("skip")
    updated = page.locator("#preview").text_content()
    assert all(old not in updated for old in ("间歇性卡顿", "家园", "2025-11-21", "0xC0000005", "重启电脑", "0x887A0005"))
    press("reset")
    assert not page.locator("input:checked").count()
    press("lang")
    assert page.locator("html").get_attribute("lang") == "en"
    press("start-diagnosis")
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
    press("start-diagnosis")
    press("stop")
    assert "pause" in page.locator("#title").inner_text().lower()
    press("back")
    assert page.locator("#stop").is_visible()


def check_recurrence(view: Locator, en: bool) -> None:
    note = view.locator(".insight", has_text="Recurring symptoms" if en else "反复出现的情况")
    assert note.is_visible()
    assert not note.locator("a, button, .approval, .plan-item").count()
    frequency, scene, dates = note.locator("tbody td").all_text_contents()
    assert frequency == ("2 crashes recorded in 30 days" if en else "近 30 天记录到 2 次闪退")
    assert scene == ("Teleport · 2" if en else "传送 · 2 次")
    assert len(set(dates.split(" · "))) == 2
    assert ("do not establish a cause" if en else "原因可能不同") in note.inner_text()


def check_months(page: Page, view: Locator, en: bool, professional: bool, js: bool) -> None:
    check_recurrence(view, en)
    assert view.locator(".readouts dd").all_text_contents()[:2] == ["12", "2"]
    details = view.locator(".insight", has_text="Record details" if en else "逐条记录")
    assert details.locator("h3").all_text_contents() == (
        ["Timeline", "Performance over time", "Device and driver", "Update checks over time"] if en else
        ["最近记录", "性能变化", "硬件与驱动", "历次更新体检"])
    assert details.locator("table").first.locator("tbody tr").count() == 12
    # November's unconfirmed version must leave its readings in the timeline and a gap in both lines.
    text = details.inner_text()
    assert all(value in text for value in ("46 → 60", "RTX3060", "39 FPS", "8100 MB"))
    sep, oct_, dec = "2026-09*" if en else "2026-09", "2026-10", "2026-12*"
    expected = {
        "crashes": [[dec, "2"]],
        "retests": [[sep, "2", "0", "0"], [oct_, "0", "0", "1"], [dec, "0", "1", "0"]],
        "sample_fps": [[sep, "47", "2"], [oct_, "52", "1"], [dec, "58", "1"]],
        "vram_mb": [[sep, "7200", "2"], [oct_, "7000", "1"], [dec, "6900", "1"]],
    }
    charts = view.locator(".history-chart")
    assert charts.count() == len(expected)
    assert not charts.locator("a, button, script, image, use, foreignObject").count()
    if not js:
        page.emulate_media(media="print")
        assert view.locator(".history-chart svg:visible").count() == len(expected)
        assert view.locator(".monthly-values table:visible").count() == len(expected)
        page.emulate_media(media="screen")
    for metric, rows in expected.items():
        svg = view.locator(f'.history-chart svg[data-metric="{metric}"][role="img"]')
        assert svg.is_visible() and svg.get_attribute("aria-label")
        section = svg.locator("xpath=ancestor::section[1]")
        months = section.locator(".history-months span").count()
        assert months == (4 if en else 13)
        assert svg.locator(".history-gap").count() == months - len(rows)
        if metric in ("sample_fps", "vram_mb"):
            assert svg.locator(".history-point").count() == len(rows)
            assert svg.locator(".history-line").count() == 1
        else:
            assert svg.locator("rect").count() == len(rows)
        fold = section.locator(".monthly-values")
        assert (fold.get_attribute("open") is not None) == professional
        assert fold.locator("table").is_visible() == professional
        if not professional:
            fold.locator("summary").click()
            fold.locator("table").wait_for(state="visible")
        assert fold.locator("tbody tr").evaluate_all(
            "rows => rows.map(row => Array.from(row.cells, cell => cell.textContent))") == rows, metric
    if js:
        settled(page)


def check_preparation(view: Locator, case: str) -> None:
    hint = view.locator(".preparation")
    assert hint.is_visible() and not hint.locator("a, button").count()
    if case == "repair-gpu":
        words = ("预计耗时", "通常较短", "难度", "简单", "先退出游戏和启动器", "重开游戏")
    else:
        words = ("预计耗时", "文件量和磁盘速度", "难度", "无需重启电脑")
        words += (("简单", "只读预览，无需退出") if case == "cache-readonly" else
                  ("一般", "预览无需退出", "写入前须退出游戏和启动器"))
    text = hint.inner_text()
    assert all(word in text for word in words) and "执行 A" not in text
    if case == "cache":
        assert "A1" in text and "A2" not in text


def check_view(page: Page, case: str, js: bool, width: int, height: int, screenshot: bool,
               *, path: Path | None = None) -> None:
    page.set_viewport_size({"width": width, "height": height})
    page.goto((path or SAMPLES / f"{case}.html").as_uri())
    assert page.locator("#player").is_visible() and not page.locator("#professional").is_visible()
    check_about(page, case in ENGLISH, width)
    if case not in PREVIEWS:
        assert not page.locator(".preparation").count()
    if case != "P1" and not case.startswith("health-history"):
        assert not page.locator('#recurrence, a[href="#recurrence"]').count()
    if case in (STANDALONE - {"repair-recovery"}) | {"incidents", "versions", "quality-profiles", "power-loss", "system"}:
        assert not page.locator("#retest-editor").count()
    if case in READ_ONLY:
        assert not page.locator(".plan-item, .copy-phrase, .copy-summary, .copy-recovery, .approval").count()
        assert page.locator(".sample-note").is_visible()
        if screenshot:
            page.screenshot(path=ROOT / ".screenshots" / f"decision-{case}-{width}x{height}.png")
        for mode in ("player", "professional"):
            page.locator(f"label[for=mode-{mode}]").click()
            view = page.locator("#" + mode)
            assert view.is_visible() and view.locator(".insight table").first.is_visible()
            if case.startswith("health-history"):
                check_months(page, view, case in ENGLISH, mode == "professional", js)
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            assert view.locator("td").evaluate_all("cells => cells.every(cell => cell.scrollWidth <= cell.clientWidth+1)")
            text = view.inner_text()
            if case.startswith("update-check"):
                assert view.locator(".review-state").count() == 6
                if case in ENGLISH:
                    assert view.locator(".review-state.unknown").count() == 6
                else:
                    assert "2.9 → 3.0" in text and "阴影质量" in text
            if case == "quality-trial":
                assert "+14" in text and "-680" in text
            if case == "quality-trial-en":
                assert "Readings only" in text and "+14" not in text
        return
    if case in ("incidents", "versions", "quality-profiles"):
        if case == "quality-profiles":
            assert all(v in page.locator("#player").inner_text() for v in ("周末拍照", "日常跑图", "1920", "90 FPS", "逐项调整"))
            assert page.locator("#player .profile-diff").count() >= 4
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
    if case in ("ping-fps", "ping-fps-en", "packet-loss", "packet-loss-en"):
        assert page.locator("#player .paired-chart .trace-line").count() == 2
        assert page.locator("#player .paired-chart .trace-event").count() == 1
    if case.startswith("packet-loss"):
        assert ("loss" if case in ENGLISH else "丢包") in page.locator("#player").text_content().lower()
    if case.startswith("scene-"):
        assert ("资源管理" if case == "scene-resources" else "订制工坊") in page.locator("#player .source-review").first.text_content()
    if case == "notebook":
        assert "电池供电" in page.locator("#player .laptop").inner_text()
    assert page.locator("#player section:not(.insight)").count() == 3
    if (case.startswith("quality-") or case == "next-visit"):
        assert page.locator("#player .insight table").last.locator("tbody tr").count() == 8
    if case == "next-visit":
        assert all(key in page.locator("#player").inner_text() for key in ("上次操作待跟进", "游戏更新体检", "调整顺序"))
    if case.startswith("repair-"):
        assert ("Repair progress" if case in ENGLISH else "修复进度") in page.locator("#player .insight").inner_text()
    if case not in ENGLISH:
        assert "AI 可以帮你做的" in page.locator("#agent-plan h2").inner_text()
        assert "需要你操作的" in page.locator("#manual-plan h2").inner_text()
    if case in STANDALONE:
        assert not page.locator("#triage, #actions, #top3, #evidence").count()
    first_screen = ["#analysis .cause", "#analysis .field"]
    if case in PREVIEWS:
        check_preparation(page.locator("#player"), case)
        first_screen.append("#player .preparation")
        assert page.locator("#player .preparation").evaluate(
            "el => el.getBoundingClientRect().bottom <= document.querySelector('.phrase').getBoundingClientRect().top")
    if case == "P1":
        check_recurrence(page.locator("#player"), False)
        first_screen.append('.review-links a[href="#recurrence"]')
        assert "近 30 天记录到 2 次闪退" in page.locator(first_screen[-1]).inner_text()
        assert page.locator("#recurrence").count() == 1
        assert all("近 30 天" not in s and "2026-12-24" not in s for s in page.locator(".share pre").all_text_contents())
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
    if case in ("retests", "feedback"):
        assert page.locator("#player .rounds li").count() == 3
    if screenshot and case in (*CURRENT, *M9_CASES, "P1", "P3", "result", "cache", "cache-only", "quality-balanced", "comparison", "stability",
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
            assert summary.locator("..").get_attribute("open") is not None
            summary.locator("..").locator(".body").wait_for(state="visible")
        assert not page.locator("#player .source-review a").count()
    check_copy(page, case, js)
    if case in ("next-visit", "P1"):
        for destination in (("recurrence",) if case == "P1" else ("checkup", "adjustments", "reminders")):
            page.locator(f'.review-links a[href="#{destination}"]').click()
            page.wait_for_function("""id => {
              const y = document.getElementById(id).getBoundingClientRect().y;
              return location.hash === '#' + id && y >= 0 && y < innerHeight;
            }""", arg=destination)
    if case == "repair-recovery":
        button = page.locator(".copy-recovery")
        phrase = page.locator("#player .recovery-request").text_content()
        assert "只预览恢复" in phrase and "执行 A" not in phrase and "LOCAL_RECOVERY" not in phrase
        assert button.is_visible() == js
        if js:
            button.click()
            assert page.evaluate("window.copied") == [phrase]
            page.evaluate("("+CAPTURE+")()")
        check_retest(page, js, False)
    if case == "share":
        check_share(page, js)
    if case in ("retests", "packet-loss-en"):
        check_retest(page, js, case in ENGLISH)
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    details = page.locator(".step-details").first
    if details.count():
        details.locator("summary").click()
        assert details.get_attribute("open") is not None
        details.locator(".body").wait_for(state="visible")
    page.locator("label[for=mode-professional]").click()
    assert not page.locator("#player").is_visible() and page.locator("#professional").is_visible()
    if case in PREVIEWS:
        check_preparation(page.locator("#professional"), case)
    if case == "P1":
        check_recurrence(page.locator("#professional"), False)
    check_about(page, case in ENGLISH, width)
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    if case in PERFORMANCE:
        assert not page.locator("#professional #top3, #professional #classification").count()
        if case not in ("monitor", "cases", "sensors"):
            assert page.locator("#professional .trace-line").count() >= 2
    if js and case not in STANDALONE | PERFORMANCE | NETWORK | {"feedback"}:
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


def settled(page: Page) -> None:
    # wait_for_function uses eval, which the guide's local-only CSP blocks.
    assert page.evaluate("""async () => {
      const start = performance.now();
      do {
        await new Promise(requestAnimationFrame);
        if (!document.getAnimations().some(a => a.playState === 'running' || a.pending)) return true;
      } while (performance.now() - start < 2000);
      return false;
    }"""), "Animations did not settle"


def check_motion(page: Page) -> None:
    """Exercise actual intermediate frames, immediate state and interrupted transitions."""
    page.set_viewport_size({"width": 1366, "height": 768})
    page.goto((ROOT / "infinity-nikki-doctor/assets/guide.html").as_uri())
    settled(page)
    entry = page.locator("#start-quality")
    entry.hover()
    settled(page)
    assert entry.evaluate("b => parseFloat(getComputedStyle(b).translate.split(' ').pop()) < 0")
    page.mouse.down()
    settled(page)
    assert entry.evaluate("b => Number(getComputedStyle(b).scale) < 1")
    page.mouse.up()
    page.locator("#q-resolution").fill("2560x1440")
    control = page.locator("input[value=suggest]")
    control.focus()
    before = control.element_handle()
    page.keyboard.press("ArrowRight")
    assert page.locator("input[value=trial]").evaluate("el => el.checked && el === document.activeElement")
    assert before.evaluate("el => el.isConnected"), "The radio group was rebuilt"
    page.evaluate("""() => {
      for (const v of ['list','compare','trial','suggest'])
        document.querySelector('input[value='+v+']').click();
    }""")
    settled(page)
    assert page.locator("#q-resolution").input_value() == "2560x1440"
    assert page.locator(".branch").evaluate("el => el.clientHeight >= el.scrollHeight - 1")
    # Direction is sampled during the click itself, independent of WebDriver latency.
    for button, sign in (("next", 1), ("back", -1)):
        direction = page.evaluate("""id => {
          document.getElementById(id).click();
          const [a] = document.querySelector('#question').getAnimations();
          return parseFloat(a.effect.getKeyframes()[0].translate);
        }""", button)
        assert direction * sign > 0 and page.locator("#title").evaluate("el => el === document.activeElement")
        settled(page)
    page.evaluate("""() => {
      for (const id of ['reset','start-diagnosis','stop']) document.getElementById(id).click();
    }""")
    assert "暂停" in page.locator("#title").inner_text()
    assert page.locator("#question").evaluate("el => !el.getAnimations().length")
    # A pending denied copy must not select a stale note on a different step.
    assert page.evaluate("""async () => {
      let deny;
      navigator.clipboard.writeText = () => new Promise((_, reject) => {deny = reject});
      document.querySelector('#next').click();
      document.querySelector('#back').click();
      deny();
      await Promise.resolve();
      return !document.querySelector('#status').textContent && !getSelection().toString();
    }""")
    page.evaluate("Element.prototype.animate = undefined")
    page.locator("#reset").click()
    page.locator("#start-quality").click()
    page.locator("label:has(input[value=compare])").click()
    assert page.locator("#q-second").is_visible()
    page.emulate_media(forced_colors="active")
    assert page.locator(".option:has(input[value=compare])").evaluate(
        "el => getComputedStyle(el).textDecorationLine.includes('underline')")
    page.emulate_media(forced_colors="none")

    page.goto((SAMPLES / "P1.html").as_uri())
    assert page.locator("#player").evaluate("el => getComputedStyle(el).animationName !== 'none'")
    settled(page)
    # The native details pseudo-element is not exposed by getAnimations() in all engines.
    # Read rendered heights on animation frames instead of relying on a specific frame rate.
    heights = page.locator(".analysis-details").evaluate("""async fold => {
      async function toggle() {
        const values = [fold.offsetHeight];
        fold.querySelector("summary").click();
        const start = performance.now();
        do {
          await new Promise(requestAnimationFrame);
          values.push(fold.offsetHeight);
        } while (performance.now() - start < 340);
        return values;
      }
      return [await toggle(), await toggle()];
    }""")
    opening, closing = heights
    assert opening[0] == closing[-1] < opening[-1] == closing[0], heights
    for frames in heights:
        assert any(opening[0] < h < opening[-1] for h in frames), frames
    # A closed disclosure still participates in native find-in-page.
    assert page.locator(".analysis-details .body").first.evaluate("""body => {
      if (!window.find) return true;
      const needle = document.createTextNode("nikki-disclosure-search-test");
      body.append(needle);
      const found = window.find(needle.data, false, false, true);
      needle.remove();
      getSelection().removeAllRanges();
      return found;
    }""")
    page.locator(".retest-card > summary").focus()
    page.keyboard.press("Enter")
    settled(page)
    page.keyboard.press("Enter")
    page.keyboard.press("Tab")
    assert page.evaluate("!document.activeElement.closest('details:not([open]) > div')")
    settled(page)
    assert not page.locator("[inert]").count()
    page.locator("#mode-player").focus()
    page.keyboard.press("ArrowRight")
    assert page.locator("#professional").is_visible()
    settled(page)
    info = page.locator(".report-info > summary")
    info.focus()
    page.keyboard.press("Enter")
    page.locator(".report-info .body").wait_for(state="visible")
    page.keyboard.press("Escape")
    assert info.evaluate("s => s === document.activeElement && !s.parentNode.open")
    page.locator(".events-fold > summary").click()
    settled(page)
    page.evaluate("""() => {
      for (const dim of ['gpu_crash','all','gpu_crash'])
        document.querySelector('button[data-dim='+dim+']').click();
    }""")
    assert page.locator(".filters [aria-pressed=true]").get_attribute("data-dim") == "gpu_crash"
    assert page.evaluate("""() => [...document.querySelectorAll('[data-dim-mode=hide]')]
      .every(row => row.hidden === (row.dataset.dim !== 'gpu_crash'))""")
    # Switching the OS preference mid-motion must settle JS and CSS immediately.
    page.emulate_media(reduced_motion="reduce")
    settled(page)
    assert page.evaluate("""() => {
      const fold = document.querySelector('.reason');
      fold.open = true;
      return !document.getAnimations().length && fold.offsetHeight > fold.querySelector('summary').offsetHeight;
    }""")
    page.emulate_media(reduced_motion="no-preference")
    settled(page)
    page.locator(".tl-mark:visible").first.click()
    # A visible event can still be moving past the pointer on a smooth scroll.
    page.wait_for_function("""async () => {
      const e = document.querySelector('.tl-list li:target');
      if (!e) return false;
      const y = scrollY;
      await new Promise(requestAnimationFrame);
      await new Promise(requestAnimationFrame);
      return y === scrollY && e.getBoundingClientRect().top >= 0 && e.getBoundingClientRect().bottom <= innerHeight;
    }""")
    page.locator('.toc a[href="#env"]').click()
    page.wait_for_function("""() => {
      const y = document.querySelector('#env').getBoundingClientRect().top;
      return y >= document.querySelector('.toc').getBoundingClientRect().bottom && y < 80;
    }""")
    assert page.locator("#env details").first.get_attribute("open") is not None
    assert page.locator(".toc [aria-current]").get_attribute("href") == "#env"
    saved = page.evaluate("""() => {
      const state = [...document.querySelectorAll('details')].map(d => d.open);
      window.dispatchEvent(new Event('beforeprint'));
      return state;
    }""")
    page.emulate_media(media="print")
    assert not page.locator("details:not([open])").count()
    assert not page.evaluate("document.getAnimations().length")
    page.emulate_media(media="screen")
    page.evaluate("window.dispatchEvent(new Event('afterprint'))")
    assert saved == page.evaluate("[...document.querySelectorAll('details')].map(d => d.open)")
    assert page.locator(".filters [aria-pressed=true]").get_attribute("data-dim") == "gpu_crash"
    settled(page)
    page.emulate_media(forced_colors="active")
    assert page.locator(".switch").evaluate("el => getComputedStyle(el,'::before').outlineStyle === 'solid'")
    assert page.locator(".filters [aria-pressed=true]").evaluate(
        "el => getComputedStyle(el).textDecorationLine.includes('underline')")


def check_touch(page: Page) -> None:
    page.goto((ROOT / "infinity-nikki-doctor/assets/guide.html").as_uri())
    page.locator("#start-retest").tap()
    page.locator("label:has(input[value=progress])").tap()
    page.locator("label:has(input[value=test])").tap()
    settled(page)
    assert page.locator(".option:has(input[value=test])").evaluate("el => getComputedStyle(el).translate === 'none'")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.goto((SAMPLES / "P1.html").as_uri())
    page.evaluate("Object.defineProperty(navigator, 'clipboard', {value:undefined}); true")
    single = page.locator(".single-copy button").first
    settled(page)
    before = single.evaluate("b => [b.offsetTop, b.offsetWidth, b.offsetHeight]")
    single.tap()
    assert selected_text(page) == "执行 A1"
    settled(page)
    assert before == single.evaluate("b => [b.offsetTop, b.offsetWidth, b.offsetHeight]")
    assert "手动复制" in page.locator(".copy-status").inner_text()
    assert single.evaluate("""b => {
      const notice = document.querySelector('.copy-status').getBoundingClientRect();
      const button = b.getBoundingClientRect();
      return button.height >= 44 && (notice.bottom < button.top || notice.top > button.bottom);
    }""")
    page.locator('.plan-jumps a[href="#manual-plan"]').tap()
    page.wait_for_function("() => document.querySelector('#manual-plan').getBoundingClientRect().top < innerHeight")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def check_print(page: Page) -> None:
    for name in PRINT:
        page.goto((SAMPLES / f"{name}.html").as_uri())
        for mode in ("player", "professional"):
            page.locator(f"label[for=mode-{mode}]").click()
            before = page.locator("details[open]").count()
            page.emulate_media(media="print")
            assert page.locator(f"#{mode}").is_visible()
            assert not page.locator(".nikki-about").is_visible()
            assert not page.locator(".copy-phrase:visible,.copy-summary:visible,.copy-recovery:visible,.retest-card:visible").count()
            if name.startswith("health-history"):
                assert page.locator(f"#{mode} .history-chart svg:visible").count() == 4
                assert page.locator(f"#{mode} .monthly-values table:visible").count() == 4
            if name in PREVIEWS:
                check_preparation(page.locator(f"#{mode}"), name)
            payload = page.pdf(format="A4", print_background=True)
            assert payload.startswith(b"%PDF-") and len(payload) > 15000
            assert page.locator("details[open]").count() == before
            page.emulate_media(media="screen")
    print(f"Chromium A4 passed {len(PRINT) * 2} views", flush=True)


def check_sample(path: Path) -> None:
    html = path.read_text(encoding="utf-8")
    for retired in ("steamcommunity.com/", "公开案例", "Public cases", "社区高频", "Community frequent"):
        assert retired not in html, f"{path.stem} still shows retired material: {retired}"
    if path.stem == "empty":
        assert "证据不足，暂时无法排列可能原因" in html and 'class="rank-row"' not in html


def render_selected(directory: Path, names: list[str]) -> None:
    if "guide" in names:
        if __package__:
            from .render_guide import render_guide
        else:
            from render_guide import render_guide
        render_guide(directory / "guide.html")
    reports = [name for name in names if name != "guide"]
    if reports:
        if __package__:
            from .render_samples import render_samples
        else:
            from render_samples import render_samples
        render_samples(directory, reports)
        for name in reports:
            check_sample(directory / f"{name}.html")


def run_quick(names: list[str]) -> None:
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(prefix="nikki-quick-") as folder:
        directory = Path(folder)
        render_selected(directory, names)
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            errors = []
            page = offline_page(browser, errors)
            for name in names:
                path = directory / f"{name}.html"
                for width, height in SIZES:
                    try:
                        if name == "guide":
                            check_guide(page, True, width, height, path=path)
                        else:
                            check_view(page, name, True, width, height, False, path=path)
                        assert not errors, errors
                    except Exception as exc:
                        raise RuntimeError(f"Quick check failed: {name} {width}x{height}") from exc
                print(f"Chromium passed {name} at desktop and mobile widths", flush=True)


def run_suite(args: argparse.Namespace) -> None:
    from playwright.sync_api import sync_playwright

    if not args.motion_only:
        assert set(CASES) == {p.stem for p in SAMPLES.glob("*.html")}, "Sample list is out of sync"
        for name in CASES:
            check_sample(SAMPLES / f"{name}.html")
    if args.screenshots:
        (ROOT / ".screenshots").mkdir(exist_ok=True)
    with sync_playwright() as pw:
        for engine in (pw.chromium, pw.firefox):
            browser = engine.launch()
            errors = []
            for check in (check_motion, check_touch):
                page = offline_page(browser, errors, motion="no-preference", touch=check is check_touch)
                check(page)
                assert not errors, errors
                page.close()
            print(f"{engine.name} passed motion frames, keyboard, touch and print state", flush=True)
            modes = [] if args.motion_only else [(True, "reduce"), (False, "reduce")]
            if args.full_motion:
                modes.append((True, "no-preference"))
            if modes:
                check_about_clicks(browser)
                print(f"{engine.name} passed About links and new-tab isolation", flush=True)
            for js, motion in modes:
                page = offline_page(browser, errors, js=js, motion=motion)
                label = f"{engine.name} JS={js} motion={motion}"
                for width, height in (*SIZES, (320, 640), (768, 1024), (1024, 768), (1440, 900)):
                    check_guide(page, js, width, height)
                    assert not errors, errors
                for path in (SAMPLES / "english.html", ROOT / "infinity-nikki-doctor/assets/guide.html"):
                    page.goto(path.as_uri())
                    if path.name == "guide.html" and js:
                        page.locator("#lang").click()
                    for width in (320, 375, 600, 601):
                        page.set_viewport_size({"width": width, "height": 812})
                        check_about(page, path.name == "english.html" or js, width)
                    assert not errors, errors
                print(f"{label} passed offline guide and About breakpoints", flush=True)
                for case in CASES:
                    for width, height in SIZES:
                        try:
                            capture = args.screenshots and engine.name == "chromium" and js and motion == "reduce"
                            check_view(page, case, js, width, height, capture)
                            assert not errors, errors
                        except Exception as exc:
                            raise RuntimeError(f"{label} {case} {width}x{height}") from exc
                print(f"{label} passed {len(CASES) * len(SIZES)} views", flush=True)
                page.close()
                if engine.name == "chromium" and js and motion == "reduce":
                    # Print on a fresh desktop viewport after the mobile/clipboard tests.
                    page = offline_page(browser, errors)
                    page.set_default_timeout(15000)
                    check_print(page)
                    assert not errors, errors
                    page.close()
            browser.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--quick", nargs="+", metavar="NAME", action="extend",
                       help="Render selected samples from source and check desktop and mobile in Chromium. "
                            "Use names from evidence/quality-review/README.md without .html, or guide.")
    modes.add_argument("--full", action="store_true", help="Check all published samples in Chromium and Firefox")
    modes.add_argument("--motion-only", action="store_true", help="Only check frames, interruptions and touch")
    parser.add_argument("--screenshots", action="store_true", help="With --full, refresh PNGs in .screenshots")
    parser.add_argument("--full-motion", action="store_true", help="With --full, replay all scenarios with motion enabled")
    args = parser.parse_args(argv)
    if (args.screenshots or args.full_motion) and not args.full:
        parser.error("--screenshots and --full-motion require --full")
    if not (args.quick or args.full or args.motion_only):
        parser.print_help()
        return
    if args.quick:
        unknown = [name for name in args.quick if name != "guide" and name not in CASES]
        if unknown:
            parser.error(f"Unknown sample(s): {', '.join(unknown)}. Use case-sensitive names without .html or guide.")
    if not __debug__:
        raise RuntimeError("The checks require assertions. Run without -O.")
    if args.quick:
        run_quick(list(dict.fromkeys(args.quick)))
    else:
        run_suite(args)


if __name__ == "__main__":
    main()
