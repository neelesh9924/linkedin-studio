"""The studios' shared look on LinkedIn Studio's page (app/static/brand.css and brand.js, docs/the-look.md), in Chrome
(headless, through Playwright), on the demo studio with its stand-ins (dev/demo_server.py: nothing real): the menu wears
each tab's and page's sticker, every one drawn; the top bar is a flood of the studio's blue, its title light, the
page's sticker at its side; a page's top holds its own sentence and its figures on seals (one Draft, never "1 Drafts"), an open post's bar staying
compact; Schedule shows Coming up as calendar pages and a step done stamped; the colours code reads are plain hex; a page
changes at once, its area rising in, what is under the pointer pressable at once; Add to queue sets the post's stamp (Queued, or Scheduled
when it goes to Publora at once) down on the bar; and under reduced motion nothing moves. Skipped without Playwright or without Chrome or Edge."""
import base64
import json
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


@pytest.fixture(scope="module")
def studio(tmp_path_factory):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    folder = tmp_path_factory.mktemp("browser-look")
    server = subprocess.Popen([sys.executable, str(ROOT / "dev" / "demo_server.py"), "--port", str(port), "--folder", str(folder)],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    info = json.loads(server.stdout.readline())
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome" if "chrome" in find_browser("").lower() else "msedge", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_default_timeout(20000)
        page.goto(info["url"])
        page.wait_for_selector("#postList .post-row")
        yield page, errors, info
        browser.close()
    server.terminate()
    server.wait(timeout=20)


def test_the_menu_wears_each_tab_and_page_s_sticker_every_one_drawn(studio):
    page, errors, _ = studio
    page.wait_for_function("[...document.querySelectorAll('.nav-mark img.sticker')].every((i) => i.complete && i.naturalWidth > 0)")
    names = page.evaluate("[...document.querySelectorAll('.nav-mark img.sticker')].map((i) => i.src.split('/art/')[1])")
    assert names == ["drafts.webp", "approved.webp", "scheduled.webp", "published.webp", "schedule.webp", "hot.webp", "bank.webp",
                     "tools.webp", "guide.webp", "settings.webp", "trash.webp"]
    assert errors == []


def test_the_top_bar_is_a_flood_of_the_studio_s_blue_with_the_page_s_sticker(studio):
    page, errors, _ = studio
    look = page.evaluate("""() => [getComputedStyle(document.getElementById('top')).backgroundColor,
      getComputedStyle(document.getElementById('title')).color, document.querySelector('#topArt img').getAttribute('src').endsWith('/art/drafts.webp')]""")
    assert look == ["rgb(29, 79, 215)", "rgb(255, 255, 255)", True]
    page.click("#goHot")
    page.wait_for_function("() => (document.querySelector('#topArt img') || {}).src?.endsWith('/art/hot.webp')")
    page.click("#tab-drafts")
    page.wait_for_function("() => (document.querySelector('#topArt img') || {}).src?.endsWith('/art/drafts.webp')")
    assert errors == []


def test_a_page_s_top_holds_its_own_sentence_and_its_figures_on_seals_the_count_in_its_number(studio):
    page, errors, _ = studio
    page.wait_for_selector("#topFigures .seal")
    out = page.evaluate("""() => [document.querySelector('#topLede #posts-said') !== null, document.querySelector('#topFigures .seal .sr-only').textContent,
      document.querySelectorAll('#postList .post-row').length, document.getElementById('top').getBoundingClientRect().height]""")
    said, figure, rows, tall = out
    assert said and figure == f"{'Draft' if rows == 1 else 'Drafts'}: {rows}" and tall >= 170   # one draft is a Draft, never "1 Drafts"
    page.click("#goSchedule")
    page.wait_for_function("() => (document.getElementById('topLede').textContent || '').startsWith('Your posting times:')")
    assert page.evaluate("[...document.querySelectorAll('#topFigures .seal .sr-only')].map((s) => s.textContent.split(':')[0])") == ["Queued", "At Publora"]
    page.click("#tab-drafts")
    page.wait_for_selector("#postList .post-row")
    page.locator("#postList .post-row").first.click()
    page.wait_for_selector("#postPage:not([hidden])")
    assert page.evaluate("() => [getComputedStyle(document.getElementById('topMore')).display, document.getElementById('top').getBoundingClientRect().height < 140]") == ["none", True]
    page.click("#tab-drafts")
    page.wait_for_selector("#topFigures .seal")
    assert errors == []


def test_schedule_shows_coming_up_as_calendar_pages_and_a_step_done_stamped(studio):
    page, errors, _ = studio
    page.click("#goSchedule")
    page.wait_for_selector("#coming-up .coming-row")
    out = page.evaluate("""() => {
      const rows = [...document.querySelectorAll('#coming-up .coming-row')]
      const done = document.querySelector('.step.done > span')
      return [rows.length > 0 && rows.every((r) => /^\d{1,2}$/.test(r.dataset.day || '') && r.dataset.mon && r.dataset.wday),
        getComputedStyle(rows.find((r) => r.classList.contains('free')) || rows[0], '::after').content.length > 2,
        !!done && getComputedStyle(done).transform !== 'none' && getComputedStyle(done).borderTopStyle === 'solid',
        !!document.querySelector('.ring-row .month-count[data-count]')]
    }""")
    assert out == [True, True, True, True]
    page.click("#tab-drafts")
    page.wait_for_selector("#topFigures .seal")
    assert errors == []


def test_schedule_s_sentence_is_in_the_top_on_a_wide_screen_and_under_coming_up_on_a_phone(studio):
    page, errors, _ = studio
    page.click("#goSchedule")
    page.wait_for_function("() => !!document.querySelector('#topLede .lede-wide') && !!document.querySelector('#coming-up .lede-narrow')")
    shown = """(sel) => { const el = document.querySelector(sel)
      return !!el && getComputedStyle(el).display !== 'none' && el.textContent.startsWith('Your posting times:') }"""
    wide = [page.evaluate(shown, "#topLede .lede-wide"), page.evaluate(shown, "#coming-up .lede-narrow")]
    page.set_viewport_size({"width": 393, "height": 852})
    try:
        phone = [page.evaluate(shown, "#topLede .lede-wide"), page.evaluate(shown, "#coming-up .lede-narrow")]
    finally:
        page.set_viewport_size({"width": 1440, "height": 900})
    assert wide == [True, False] and phone == [False, True]   # one sentence, in one place at a time
    assert errors == []


def test_the_colours_code_reads_are_plain_hex_and_a_page_changes_at_once_rising_in(studio):
    page, errors, _ = studio
    hexes = page.evaluate("""() => {
      const css = getComputedStyle(document.documentElement)
      return ['--accent', '--text', '--text-2', '--text-3', '--bg', '--surface', '--line', '--accent-soft', '--flood', '--on-flood', '--seal',
        '--menu', '--on-menu'].filter((name) => !/^#[0-9a-f]{6}$/.test(css.getPropertyValue(name).trim()))
    }""")
    assert hexes == []
    out = page.evaluate("""async () => {
      location.hash = '#~tools'
      await new Promise((done) => addEventListener('hashchange', done, { once: true }))
      await new Promise((done) => setTimeout(done, 30))
      const b = document.getElementById('goGuide').getBoundingClientRect()
      const at = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2)
      return [!document.getElementById('toolsPage').hidden, document.querySelector('.main').getAnimations().length > 0, !!at && !!at.closest('#goGuide')]
    }""")
    assert out == [True, True, True]          # shown at once, its area rising in, and what is under the pointer can be pressed
    page.click("#tab-drafts")
    page.wait_for_selector("#topFigures .seal")
    assert errors == []


def test_add_to_queue_sets_the_post_s_stamp_down_on_the_top_bar(studio):
    page, errors, _ = studio
    page.click("#tab-approved")
    page.wait_for_function("() => location.hash === '#~posts-approved' && document.querySelector('#postList .post-row')")
    page.locator("#postList .post-row").first.click()
    page.wait_for_selector("#topActions [data-act=queue]")
    page.wait_for_function("() => document.getElementById('topStamp').dataset.stamp === 'Approved'")
    page.click("#topActions [data-act=queue]")
    went = "['Queued', 'Scheduled'].includes(document.getElementById('topStamp').dataset.stamp)"   # queued, or at Publora at once
    page.wait_for_function(f"() => document.querySelector('#dialog[open]') || {went}")
    if page.locator("#dialog[open] .dialog-foot .btn.primary").count():                   # Before you confirm, when it asks
        page.click("#dialog[open] .dialog-foot .btn.primary")
    page.wait_for_function(f"() => {went} && !document.getElementById('topStamp').hidden")
    stamp = page.evaluate("""() => { const s = document.getElementById('topStamp');
      return [s.classList.contains('lands'), s.classList.contains('queued') || s.classList.contains('ok'), s.getAttribute('aria-hidden'), s.textContent]; }""")
    assert stamp == [True, True, "true", ""]                           # set down as it changed; its word drawn (data-stamp), never among the bar's words
    assert errors == []


def test_under_reduced_motion_nothing_moves(studio):
    page, errors, info = studio
    page.emulate_media(reduced_motion="reduce")
    page.goto(info["url"])
    page.wait_for_selector("#topFigures .seal")
    page.click("#goSchedule")
    page.wait_for_function("() => !document.getElementById('schedulePage').hidden")
    page.click("#tab-drafts")
    page.wait_for_selector("#topFigures .seal")
    out = page.evaluate("""() => [document.getAnimations().filter((a) => a.playState === 'running').length,
      [...document.querySelectorAll('[data-count]')].every((el) => el.textContent === el.dataset.count)]""")
    page.emulate_media(reduced_motion="no-preference")
    assert out == [0, True]
    assert errors == []

# ───────────── the stickers keep to their bands (docs/the-look.md) ─────────────
# In the page: every decorative sticker in a band (a page's top, a bar) wholly inside the band's own ground, clear of its
# edge strip (the 15 px its ::after draws from 1 px above its foot) with room to spare, over no control, text, seal, panel
# or card, and taking no pointer; the bar's stamp held to the same.
STICKERS_JS = r"""(room) => {
  const visible = (el) => {
    for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
      const s = getComputedStyle(n)
      if (s.display === 'none' || s.visibility === 'hidden' || Number(s.opacity) === 0) return false
    }
    const r = el.getBoundingClientRect()
    return r.width > 0 && r.height > 0
  }
  const meets = (a, b) => a.left < b.right - 1 && a.right > b.left + 1 && a.top < b.bottom - 1 && a.bottom > b.top + 1
  const name = (el) => `${el.tagName.toLowerCase()}${el.id ? `#${el.id}` : ''}${el.classList.length ? `.${[...el.classList].slice(0, 2).join('.')}` : ''}`
    + (el.tagName === 'IMG' ? ` (${(el.getAttribute('src') || '').split('/').pop()})` : ` “${(el.innerText || el.getAttribute('aria-label') || '').trim().slice(0, 28)}”`)
  // a box as it shows: clipped by every box from `from` up that clips what it holds (what scrolls it)
  const clipped = (r, from) => {
    for (let n = from; n && n !== document.documentElement; n = n.parentElement) {
      if (getComputedStyle(n).overflow === 'visible') continue
      const c = n.getBoundingClientRect()
      r = { left: Math.max(r.left, c.left), right: Math.min(r.right, c.right), top: Math.max(r.top, c.top), bottom: Math.min(r.bottom, c.bottom) }
    }
    return r
  }
  const shown = (el) => clipped(el.getBoundingClientRect(), el.parentElement)
  const found = []
  const subjects = []
  const all = [...document.querySelectorAll('img.sticker')]
  for (const sticker of document.querySelectorAll('img.sticker, .top-stamp, .head-stamp')) {
    if (!visible(sticker) || sticker.closest('.nav-mark, .state-art, dialog, .flying, .msg, button, a')) continue
    const band = sticker.closest('.flood, .topbar, .new-head, .assist-head, .job-head')
    if (!band) continue
    let box = band.getBoundingClientRect()
    let last = band
    const parts = [band]
    for (let next = band.nextElementSibling; next && next.classList.contains('flood') && Math.abs(next.getBoundingClientRect().top - box.bottom) < 2; next = next.nextElementSibling) {
      const r = next.getBoundingClientRect()
      box = { left: Math.min(box.left, r.left), right: Math.max(box.right, r.right), top: box.top, bottom: r.bottom }
      last = next
      parts.push(next)
    }
    // the part of it that shows: what scrolls its band may take it out of sight (a top's sticker drifting up as the
    // page scrolls it away), its band never (a sticker cut by its own band is a sticker cut)
    const s = clipped(sticker.getBoundingClientRect(), band.parentElement)
    if (s.right - s.left < 1 || s.bottom - s.top < 1) continue
    const after = getComputedStyle(last, '::after')
    const edged = after.content !== 'none' && after.display !== 'none' && Number(after.opacity) > 0
    if (edged && meets(s, { left: box.left, right: box.right, top: box.bottom - 1 - room, bottom: box.bottom + 14 })) found.push(`${name(sticker)} meets the edge of ${name(last)}`)
    if (s.top < box.top - 0.5 || s.left < box.left - 0.5 || s.right > box.right + 0.5 || s.bottom > box.bottom + 0.5) found.push(`${name(sticker)} outside its band ${name(band)}`)
    // what it could cover: the part of each that shows, and for one outside the band only where the sticker itself is
    // outside the band (behind the band, a thing is the band's to hide, not the sticker's)
    for (const el of document.querySelectorAll('button, a[href], input, select, textarea, h1, h2, h3, h4, p, .seal, .panel, .card, .chip')) {
      if (el.contains(sticker) || sticker.contains(el) || !visible(el)) continue
      const r = shown(el)
      if (!meets(s, r)) continue
      const o = { left: Math.max(s.left, r.left), right: Math.min(s.right, r.right), top: Math.max(s.top, r.top), bottom: Math.min(s.bottom, r.bottom) }
      const inBand = parts.some((part) => part.contains(el))
      const behindBand = !inBand && o.left >= box.left - 0.5 && o.right <= box.right + 0.5 && o.top >= box.top - 0.5 && o.bottom <= box.bottom + 0.5
      if (!behindBand) found.push(`${name(sticker)} covers ${name(el)}`)
    }
    if (sticker.tagName === 'IMG') {
      if (getComputedStyle(sticker).pointerEvents !== 'none') found.push(`${name(sticker)} takes the pointer`)
      subjects.push({ index: all.indexOf(sticker), name: name(sticker) })
    }
  }
  return { found, subjects }
}"""
# the time-driven motion finished (a sticker at rest, a pop landed); the reader's scroll-driven motion kept
SETTLE_JS = r"""() => {
  for (const a of document.getAnimations()) {
    const t = a.effect && a.effect.getComputedTiming()
    if (a.timeline === document.timeline && t && t.iterations !== Infinity) a.finish()
  }
}"""
# how many of a sticker's own pixels (it drawn with no edge anywhere, against the same ground without it) change when the
# edges come back: none, when nothing paints over it
COMPARE_JS = r"""async ([normal, noEdge, bare]) => {
  const load = async (b64) => {
    const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))
    const bitmap = await createImageBitmap(new Blob([bytes], { type: 'image/png' }))
    const canvas = new OffscreenCanvas(bitmap.width, bitmap.height)
    const g = canvas.getContext('2d')
    g.drawImage(bitmap, 0, 0)
    return g.getImageData(0, 0, bitmap.width, bitmap.height).data
  }
  const [a, b, c] = await Promise.all([normal, noEdge, bare].map(load))
  const far = (p, q, i) => Math.abs(p[i] - q[i]) + Math.abs(p[i + 1] - q[i + 1]) + Math.abs(p[i + 2] - q[i + 2]) > 36
  let own = 0
  let changed = 0
  for (let i = 0; i < a.length; i += 4) {
    if (!far(b, c, i)) continue
    own++
    if (far(a, b, i)) changed++
  }
  return { own, changed }
}"""
EDGES_OFF = ".edged::after, .new-head::after, .assist-head::after, .job-head::after { visibility: hidden !important; }"
SCROLL_JS = """(by) => {
  for (const el of [document.scrollingElement, ...document.querySelectorAll('*')]) {
    if (!el || !el.getClientRects().length) continue
    const s = getComputedStyle(el)
    if (by === 0) { if (el.scrollTop) el.scrollTop = 0; continue }
    if ((el === document.scrollingElement || /(auto|scroll)/.test(s.overflowY)) && el.scrollHeight > el.clientHeight + 10) el.scrollTop += by
  }
}"""


def _sticker_pixels(p, subjects):
    """The pixel test: each band sticker's box shot as it is, with the edges hidden, and with the edges and the sticker hidden."""
    out = []
    view = p.viewport_size
    for subject in subjects:
        r = p.evaluate("(i) => { const b = document.querySelectorAll('img.sticker')[i].getBoundingClientRect(); return { x: b.left, y: b.top, w: b.width, h: b.height } }",
                       subject["index"])
        x, y = max(0, int(r["x"]) - 2), max(0, int(r["y"]) - 2)
        clip = {"x": x, "y": y, "width": min(view["width"], int(r["x"] + r["w"]) + 3) - x, "height": min(view["height"], int(r["y"] + r["h"]) + 3) - y}
        if clip["width"] < 8 or clip["height"] < 8:
            continue
        normal = base64.b64encode(p.screenshot(clip=clip)).decode()
        p.evaluate("(css) => { const s = new CSSStyleSheet(); s.replaceSync(css); document.adoptedStyleSheets = [...document.adoptedStyleSheets, s]; window.__edgesOff = s }", EDGES_OFF)
        no_edge = base64.b64encode(p.screenshot(clip=clip)).decode()
        p.evaluate("(i) => { document.querySelectorAll('img.sticker')[i].style.visibility = 'hidden' }", subject["index"])
        bare = base64.b64encode(p.screenshot(clip=clip)).decode()
        p.evaluate("(i) => { document.querySelectorAll('img.sticker')[i].style.visibility = ''; "
                   "document.adoptedStyleSheets = document.adoptedStyleSheets.filter((s) => s !== window.__edgesOff) }", subject["index"])
        seen = p.evaluate(COMPARE_JS, [normal, no_edge, bare])
        if seen["changed"] > 6:
            out.append(f"{subject['name']}: {seen['changed']} of its {seen['own']} pixels covered by an edge")
    return out


def _stickers_kept(p, where):
    """A place looked at as it is and with its scrolling parts moved on a little (a top condensed, a bar stuck)."""
    said = []
    for by in (0, 140):
        if by:
            p.evaluate(SCROLL_JS, by)
            p.wait_for_timeout(350)
        p.evaluate(SETTLE_JS)
        p.wait_for_timeout(150)
        seen = p.evaluate(STICKERS_JS, 4)
        said += [f"{where}{' scrolled' if by else ''}: {f}" for f in seen["found"] + _sticker_pixels(p, seen["subjects"])]
    p.evaluate(SCROLL_JS, 0)
    return said


def test_every_sticker_keeps_to_its_band_never_cut_by_an_edge(studio):
    page, errors, info = studio
    context = page.context.browser.new_context(viewport={"width": 1920, "height": 1040}, bypass_csp=True)
    p = context.new_page()
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.goto(info["url"])
    p.wait_for_selector("#postList .post-row")
    kept = []
    for width, height in ((1920, 1040), (393, 852)):
        p.set_viewport_size({"width": width, "height": height})
        for name in ("posts-drafts", "posts-approved", "posts-scheduled", "posts-published", "schedule", "hot", "bank", "tools", "guide", "settings", "trash"):
            p.evaluate("(h) => { location.hash = h }", "#~" + name)
            p.wait_for_timeout(1300)
            p.mouse.move(2, height - 2)
            kept += _stickers_kept(p, f"{width} {name}")
        p.evaluate("() => { location.hash = '#~posts-drafts' }")
        p.wait_for_selector("#postList .post-row")
        p.locator("#postList .post-row").first.click()
        p.wait_for_selector("#postPage:not([hidden])")
        p.wait_for_timeout(1200)
        p.mouse.move(2, height - 2)
        kept += _stickers_kept(p, f"{width} an open post")
    context.close()
    assert kept == []
    assert errors == []
