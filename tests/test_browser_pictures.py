"""ChatGPT and Gemini side by side in the page itself (the owner's word, 3 Dec 2026), in Chrome (headless, through
Playwright) on the demo studio with its stand-ins (dev/demo_server.py --pictures: a stand-in Codex and a stand-in agy,
both signed in; no real picture is made). A post's chat asked for an illustration shows the two side by side under the
run's steps, each with its picture, its name and its button, and how long until ChatGPT's is used; said aloud once;
every word at WCAG AA and a focus ring on each button, in light and dark, at 1440 and at 393 (both still side by side,
nothing off the side); reached by keyboard from the chat box and picked with Enter; the picture then kept with the
post, as Gemini's. Settings › Gemini: found by itself, signed in, what is left of the allowance. SHOTS=<folder> keeps a
picture of each. Skipped without Playwright or without Chrome or Edge."""
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from launch import find_browser  # noqa: E402

pytestmark = pytest.mark.skipif(not find_browser(""), reason="needs Chrome or Edge")
SHOTS = os.environ.get("SHOTS", "")

# In the page: every word in a part, against what is behind it, at AA (4.5:1; 3:1 for large words), and the ring of the
# focused element (its outline against the ground round it, 3:1): what falls short, as lines.
LEGIBLE = """(selector) => {
  const parse = (c) => { const m = c && c.match(/rgba?\\(([^)]+)\\)/); if (!m) return null;
    const p = m[1].split(/[\\s,/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; };
  const over = (t, b) => [0, 1, 2].map((i) => t[i] * t[3] + b[i] * (1 - t[3])).concat(1);
  const lin = (v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  const lum = (c) => 0.2126 * lin(c[0] / 255) + 0.7152 * lin(c[1] / 255) + 0.0722 * lin(c[2] / 255);
  const ratio = (a, b) => (Math.max(lum(a), lum(b)) + 0.05) / (Math.min(lum(a), lum(b)) + 0.05);
  const ground = (el) => { const layers = [];
    for (let n = el; n; n = n.parentElement) { const s = getComputedStyle(n); if (s.backgroundImage !== 'none') return null;
      const c = parse(s.backgroundColor); if (c && c[3] > 0) layers.push(c); if (c && c[3] >= 1) break; }
    let base = [255, 255, 255, 1]; for (let i = layers.length - 1; i >= 0; i--) base = over(layers[i], base); return base; };
  const low = [];
  const root = document.querySelector(selector);
  if (!root) return [`nothing at ${selector}`];
  for (const el of [root, ...root.querySelectorAll('*')]) {
    if (!el.getClientRects().length || el.closest('[hidden]')) continue;
    const words = [...el.childNodes].filter((n) => n.nodeType === 3 && n.textContent.trim()).map((n) => n.textContent).join(' ');
    if (!words) continue;
    const s = getComputedStyle(el), under = ground(el), fg = parse(s.color);
    if (!under || !fg) continue;
    const large = parseFloat(s.fontSize) >= 24 || (parseFloat(s.fontSize) >= 18.66 && Number(s.fontWeight) >= 700);
    const got = ratio(over(fg, under), under);
    if (got < (large ? 3 : 4.5)) low.push(`${el.tagName} "${words.trim().slice(0, 30)}" ${got.toFixed(2)}:1`);
  }
  const focus = document.activeElement;
  if (focus && root.contains(focus)) {
    const s = getComputedStyle(focus);
    const ring = parse(s.outlineColor), round = ground(focus.parentElement);
    if (s.outlineStyle === 'none' || parseFloat(s.outlineWidth) < 2 || !ring || !round || ratio(over(ring, round), round) < 3)
      low.push(`the ring of ${focus.textContent.trim()}: ${s.outlineStyle} ${s.outlineWidth} ${s.outlineColor}`);
  }
  return low;
}"""


@pytest.fixture(scope="module")
def studio(tmp_path_factory):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    folder = tmp_path_factory.mktemp("pictures")
    server = subprocess.Popen([sys.executable, str(ROOT / "dev" / "demo_server.py"), "--port", str(port), "--folder", str(folder),
                               "--pictures"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    info = json.loads(server.stdout.readline())
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome" if "chrome" in find_browser("").lower() else "msedge", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_default_timeout(30000)
        page.goto(info["url"])
        page.wait_for_selector("#postList .post-row")
        yield page, errors
        browser.close()
    server.terminate()
    server.wait(timeout=20)


def shot(page, name, locator=None):
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        (locator or page).screenshot(path=str(Path(SHOTS) / f"{name}.png"))


def to_button(page, by):
    """From the chat box back to a pick's button, by keyboard (Shift+Tab), as a keyboard user reaches it."""
    page.focus("#askText")
    for _ in range(30):
        page.keyboard.press("Shift+Tab")
        if page.evaluate("(by) => document.activeElement && document.activeElement.dataset.use === by", by):
            return True
    return False


def test_both_pictures_side_by_side_to_pick_one_and_the_gemini_card(studio):
    page, errors = studio
    page.click("#tab-drafts")
    row = page.locator("#postList .post-row", has_text="14 March").first
    post = int(row.get_attribute("data-post"))
    row.click()
    page.wait_for_function(f"() => location.hash === '#post-{post}'")
    page.evaluate("""() => { window.saidAloud = []; const region = document.getElementById('announce') || document.querySelector('[aria-live=polite]');
      new MutationObserver(() => { if (region.textContent) window.saidAloud.push(region.textContent) })
        .observe(region, { childList: true, characterData: true, subtree: true }); }""")
    page.fill("#askText", "An illustration please")
    page.press("#askText", "Enter")
    pick = page.locator("#activity .pick")
    pick.wait_for(timeout=60000)
    page.wait_for_function("() => [...document.querySelectorAll('#activity .pick img')].filter((i) => i.complete && i.naturalWidth > 0).length === 2")
    assert pick.locator("figcaption").all_inner_texts() == ["ChatGPT", "Gemini"]
    assert pick.locator("[data-use]").all_inner_texts() == ["Use ChatGPT’s", "Use Gemini’s"]
    assert pick.locator("h3").inner_text() == "Pick a picture"
    words = pick.locator(".pick-words").inner_text()
    assert words.startswith("ChatGPT and Gemini each drew one of “A calm desk at night") and words.endswith("Claude waits for your pick."), words
    assert [a.split(":")[0] for a in pick.locator("img").evaluate_all("(imgs) => imgs.map((i) => i.alt)")] == ["ChatGPT’s picture", "Gemini’s picture"]
    page.wait_for_timeout(2500)
    said = page.evaluate("() => window.saidAloud.filter((s) => /each drew a picture: pick one in the chat/.test(s)).length")
    assert said == 1, ("said aloud once", said, page.evaluate("() => window.saidAloud"))

    for width, height in ((1440, 900), (393, 852)):
        page.set_viewport_size({"width": width, "height": height})
        for theme in ("light", "dark"):
            page.evaluate("(t) => window.studioTheme.set(t)", theme)
            page.wait_for_timeout(250)
            boxes = pick.locator("figure").evaluate_all("(fs) => fs.map((f) => { const r = f.getBoundingClientRect(); return [Math.round(r.top), Math.round(r.left), Math.round(r.width)]; })")
            assert boxes[0][0] == boxes[1][0] and boxes[0][1] < boxes[1][1] and min(b[2] for b in boxes) >= 120, (width, theme, boxes)
            wide = page.evaluate("() => [document.documentElement.scrollWidth, innerWidth]")
            assert wide[0] <= wide[1], (width, theme, wide)
            for by in ("chatgpt", "gemini"):
                assert to_button(page, by), (width, theme, by)
                assert page.evaluate(LEGIBLE, "#activity .pick") == [], (width, theme, by)
            page.focus("#askText")
            pick.scroll_into_view_if_needed()
            shot(page, f"li-picker-{width}-{theme}")
    page.evaluate("() => window.studioTheme.set('light')")
    page.set_viewport_size({"width": 1440, "height": 900})

    assert to_button(page, "gemini")
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.activeElement && document.activeElement.id === 'askText'")
    page.wait_for_function("() => !document.querySelector('#activity .activity')", timeout=60000)
    reply = page.locator("#messages .msg-picture").last
    reply.wait_for()
    assert reply.locator("small").inner_text().endswith("· Gemini"), "kept with the post, as Gemini's"

    page.evaluate("location.hash = '#~settings-gemini'")
    card = page.locator("#settings-gemini")
    card.get_by_text("agy is signed in to your Google plan").wait_for(timeout=60000)
    assert card.locator('[data-found="gemini"]').inner_text() == "Found by itself"
    assert page.input_value("#gemini-path").endswith("fake_agy.py")
    facts = card.locator(".facts").inner_text()
    assert "This week’s allowance" in facts and "100% left, renews Thu 10 Dec" in facts and "98% left, renews Thu 3 Dec" in facts, facts
    for theme in ("light", "dark"):
        page.evaluate("(t) => window.studioTheme.set(t)", theme)
        page.wait_for_timeout(250)
        assert page.evaluate(LEGIBLE, "#settings-gemini") == [], theme
        card.scroll_into_view_if_needed()
        shot(page, f"li-settings-gemini-{theme}", card)
        shot(page, f"li-settings-chatgpt-{theme}", page.locator("#settings-chatgpt"))
    page.evaluate("() => window.studioTheme.set('auto')")
    assert errors == []
