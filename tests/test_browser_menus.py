"""Right-click options in Chrome (headless, through Playwright), on the demo studio with its stand-ins: each thing with
buttons of its own lists those same actions (the studios' shared brand.js menu), in their words, Delete last and in red,
and each runs what its button runs. Delete goes the studio's way: a post to the Trash through the gear's own dialog, a
picture through its own Delete…, a Hot topics item gone for good with Undo. Fields and the sidebar's tabs keep the
browser's own menu. Skipped without Playwright or without Chrome or Edge. Made-up words only."""
import json
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from support import PNG

playwright = pytest.importorskip("playwright.sync_api")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from launch import find_browser  # noqa: E402

pytestmark = pytest.mark.skipif(not find_browser(""), reason="needs Chrome or Edge")
TITLES = "() => [...document.querySelectorAll('#hotPage .hot-title')].map((a) => a.textContent)"
STILL = """() => new Promise((done) => {
  let last = performance.now();
  const moved = () => { last = performance.now(); };
  document.addEventListener("scroll", moved, true);
  const look = () => (performance.now() - last > 600 ? (document.removeEventListener("scroll", moved, true), done()) : setTimeout(look, 100));
  look();
})"""
LOADED = "() => [...document.images].every((i) => i.complete || !i.getClientRects().length || i.getBoundingClientRect().top > innerHeight)"
ITEMS = """() => { const box = document.querySelector(".ctx-menu");
  return box && [...box.querySelectorAll(".ctx-item")].map((b) => [b.textContent, b.classList.contains("danger"),
    b.getAttribute("aria-disabled") === "true"]); }"""


@pytest.fixture(scope="module")
def studio(tmp_path_factory):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    folder = tmp_path_factory.mktemp("browser-menus")
    server = subprocess.Popen([sys.executable, str(ROOT / "dev" / "demo_server.py"), "--port", str(port), "--folder", str(folder)],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    info = json.loads(server.stdout.readline())
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome" if "chrome" in find_browser("").lower() else "msedge", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        context.grant_permissions(["clipboard-read", "clipboard-write"], origin=f"http://127.0.0.1:{port}")
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_default_timeout(20000)
        page.goto(info["url"])
        page.wait_for_selector("#postList .post-row")
        yield page, errors
        browser.close()
    server.terminate()
    server.wait(timeout=20)


def listed(page, has_text, tab="drafts"):
    """A post's row in its tab's list, the tab picked in the sidebar."""
    page.click(f"#tab-{tab}")
    page.wait_for_function("(t) => location.hash === `#~posts-${t}` && !document.getElementById('postsPage').hidden"
                           " && (document.getElementById('posts-title') || {}).textContent === t[0].toUpperCase() + t.slice(1)", arg=tab)
    return page.locator("#postList .post-row", has_text=has_text).first


def options(page, target, **where):
    """Right-clicks target, once its pictures are in and nothing has scrolled for a moment: its list, each item as (its
    words, in red, shut). A scroll shuts the list (brand.js), and a page settling after a change can scroll: then again."""
    for _ in range(3):
        page.wait_for_function(LOADED)
        page.evaluate(STILL)
        target.click(button="right", **where)
        try:
            page.locator(".ctx-menu").wait_for(timeout=4000)
        except playwright.TimeoutError:
            continue
        items = page.evaluate(ITEMS)
        if items is not None:
            return [tuple(item) for item in items]
    raise AssertionError("No list stayed open on a right-click.")


def pick(page, words):
    """Picks an item of the open list by the keyboard (its focus, then Enter): a pointer's click waits for the list to
    stand still, which a busy machine can stretch past the timeout."""
    page.locator(".ctx-menu").get_by_role("menuitem", name=words, exact=True).focus()
    page.keyboard.press("Enter")
    page.locator(".ctx-menu").wait_for(state="detached")


def no_menu(page, target):
    """A right-click that leaves the browser's own menu: no list of ours comes."""
    target.click(button="right")
    page.wait_for_timeout(300)
    assert page.locator(".ctx-menu").count() == 0
    page.keyboard.press("Escape")


def idle(page):
    page.wait_for_function("() => !document.querySelector('#activity .activity')", timeout=30000)


def test_a_posts_row_goes_to_the_trash_through_the_gears_dialog_and_the_trash_puts_it_back(studio):
    page, errors = studio
    no_menu(page, page.locator("#tab-drafts"))                         # the sidebar's tabs: the browser's own
    row = listed(page, "On 14 March")
    assert options(page, row) == [("Open", False, False), ("New draft from this", False, False), ("Move to Trash…", True, False)]
    assert row.evaluate("(el) => el.classList.contains('ctx-on')")     # ringed while its list is open
    page.keyboard.press("Escape")
    page.locator(".ctx-menu").wait_for(state="detached")
    assert not row.evaluate("(el) => el.classList.contains('ctx-on')")
    options(page, row)
    pick(page, "Move to Trash…")
    dialog = page.locator("dialog[open]")
    assert dialog.locator("h2").inner_text() == "Move “A dated thing you stopped doing” to the Trash?"   # the gear's own
    dialog.get_by_role("button", name="Move to Trash").click()
    page.locator(".toast", has_text="Moved to the Trash").wait_for()
    page.wait_for_function("() => !document.querySelector('#postList .post-row')")
    page.click("#goTrash")
    gone = page.locator("#trashPage .trash-row").first
    assert options(page, gone) == [("Put back", False, False), ("Delete forever…", True, False)]
    pick(page, "Put back")
    page.wait_for_function("() => document.activeElement.closest('#trashPage .result.ok')")
    listed(page, "On 14 March").wait_for()                              # back among the drafts
    at_publora = listed(page, "Our deploys", "scheduled")               # it can't go to the Trash: none offered
    assert [words for words, _, _ in options(page, at_publora)] == ["Open", "New draft from this"]
    page.keyboard.press("Escape")
    assert errors == []


def test_a_post_its_pictures_and_the_chat_list_their_own_buttons_and_run_them(studio):
    page, errors = studio
    listed(page, "On 14 March").click()
    page.wait_for_selector(".li-read")
    said = options(page, page.locator("#postPage .li-card"), position={"x": 30, "y": 30})
    assert [words for words, _, _ in said] == ["Edit text", "Copy", "Audit", "New hook", "Shorter", "More technical",
                                               "Carousel", "New draft from this", "Move to Trash…"]
    assert [words for words, red, _ in said if red] == ["Move to Trash…"]
    pick(page, "Edit text")                                            # what Edit text does: the editor, open
    page.wait_for_selector("#postPage .li-body textarea")
    no_menu(page, page.locator("#postPage .li-body textarea"))         # a field: the browser's own
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="Attach files").click()
    chooser.value.set_files(files=[{"name": "chart.png", "mimeType": "image/png", "buffer": PNG}])
    assert options(page, page.locator("#askFiles .att-chip")) == [("Remove", False, False)]   # its ×
    pick(page, "Remove")
    page.wait_for_function("() => !document.querySelector('#askFiles .att-chip')")
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="Attach files").click()
    chooser.value.set_files(files=[{"name": "chart.png", "mimeType": "image/png", "buffer": PNG}])
    page.fill("#askText", "Here is the chart for it")
    page.keyboard.press("Enter")
    page.wait_for_selector("#messages .msg.user a.att-chip")
    idle(page)
    reply = page.locator("#messages .msg.claude").last
    assert options(page, reply.locator(".prose")) == [("Copy", False, False)]
    pick(page, "Copy")
    assert page.evaluate("navigator.clipboard.readText()") == reply.locator(".prose").inner_text().strip()
    assert options(page, page.locator("#messages .msg.user .bubble").last) == [("Add chart.png to the post", False, False)]
    pick(page, "Add chart.png to the post")
    page.wait_for_selector(".li-media img")
    tile = page.locator('#postPage [data-card="pictures"] .thumb').first
    assert options(page, tile.locator("img")) == [("Remove from post", False, False)]
    pick(page, "Remove from post")
    page.wait_for_function("() => document.querySelector('#postPage .li-media').hidden")
    assert options(page, tile.locator("img")) == [("Add to the post", False, False), ("Delete…", True, False)]
    pick(page, "Delete…")
    page.locator("dialog[open]").get_by_role("button", name="Delete the picture").click()   # its own confirmation
    page.wait_for_function("() => !document.querySelector('#postPage [data-card=\"pictures\"] .thumb')")
    assert errors == []


def test_hot_topics_right_click_deletes_an_item_for_good_and_undo_brings_it_back(studio):
    page, errors = studio
    page.click("#goHot")
    page.wait_for_selector('#hotPage ol[aria-labelledby="hot-best"] .hot-row', timeout=60000)
    page.wait_for_function("() => !document.querySelector('#hotPage .hot-rank.none')", timeout=60000)
    first = page.locator('#hotPage ol[aria-labelledby="hot-best"] .hot-row').first
    title = first.locator(".hot-title").inner_text()
    assert options(page, first.locator(".hot-rank")) == [("Draft a post", False, False), ("Open the article", False, False),
                                                          ("Copy link", False, False), ("Delete", True, False)]
    pick(page, "Copy link")
    page.locator(".toast", has_text="Link copied").wait_for()
    assert page.evaluate("navigator.clipboard.readText()") == "https://example.com/news/1"
    first.get_by_role("button", name=re.compile("^Draft a post from")).focus()
    page.keyboard.press("Shift+F10")                                   # by keyboard: the list by the item, its first focused
    page.locator(".ctx-menu").wait_for()
    assert page.evaluate("document.activeElement.textContent") == "Draft a post"
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")                                        # Delete
    page.wait_for_function(f"(t) => !({TITLES})().includes(t)", arg=title)
    assert page.evaluate("document.activeElement.classList.contains('hot-title')")   # on the item after it
    page.locator(".toast", has_text="Deleted from Hot topics").get_by_role("button", name="Undo").click()
    page.wait_for_function(f"(t) => ({TITLES})()[0] === t", arg=title)   # back, in its place
    fold = page.locator("#hot-tidied")
    assert fold.locator("summary").inner_text() == "Tidied away: 2 items, not for you or past their days"
    fold.locator("summary").click()
    quokka = fold.locator(".hot-row", has_text="Quokka")
    assert [words for words, _, _ in options(page, quokka.locator(".hot-facts"))] == ["Draft a post", "Open the article",
                                                                                     "Copy link", "Delete"]
    pick(page, "Delete")
    page.wait_for_function("() => document.querySelector('#hot-tidied summary').textContent.startsWith('Tidied away: 1 item,')")
    kept = page.evaluate("fetch('/api/hot').then((r) => r.json()).then((d) => d.topics.map((t) => t.title))")
    assert title in kept and not any("Quokka" in t for t in kept)      # deleted for good: not in what the studio sends
    assert errors == []


def test_coming_up_lists_a_posts_own_buttons(studio):
    page, errors = studio
    page.click("#goSchedule")
    row = page.locator("#coming-up .coming-row.publora").first
    row.wait_for()
    assert options(page, row.locator(".coming-when")) == [("Open", False, False)]   # at Publora: no tools of its own
    pick(page, "Open")
    page.wait_for_function("() => /^#post-\\d+$/.test(location.hash) && document.getElementById('title').textContent === 'Deploy time'")
    assert errors == []
