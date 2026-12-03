"""The pages beside the posts in Chrome (headless, through Playwright), on the demo studio with its stand-ins: Ask Claude
on a locked post, Settings' sections and the account, You in the preview, Schedule's order, the Guide's pictures and
its practice editor, the post style, how many each tab's page says there are (the sidebar saying none), and the posting
queue. Skipped without Playwright or without Chrome or Edge. Made-up words only."""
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
# a key's box as drawn: its type, whether it shows as dots ("disc") or as text ("none"), and its autocomplete
MASK = "(el) => [el.type, getComputedStyle(el).getPropertyValue('-webkit-text-security'), el.getAttribute('autocomplete')]"


@pytest.fixture(scope="module")
def studio(tmp_path_factory):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    folder = tmp_path_factory.mktemp("browser-pages")
    # The demo's made-up Story Bank and voice profile, already filled in: every Getting set up step is then done.
    (folder / "skills" / "references").mkdir(parents=True)
    for template, name in (("bank-template.md", "story-bank.md"), ("voice-template.md", "voice-profile.md")):
        text = (ROOT / "dev" / "demo" / template).read_text(encoding="utf-8").replace("- filled: no", "- filled: yes")
        (folder / "skills" / "references" / name).write_text(text, encoding="utf-8")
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
        yield page, errors
        browser.close()
    server.terminate()
    server.wait(timeout=20)


def listed(page, has_text, tab="drafts"):
    """A post's row in its tab's list, the tab picked in the sidebar."""
    page.click(f"#tab-{tab}")
    page.wait_for_function("(t) => location.hash === `#~posts-${t}` && !document.getElementById('postsPage').hidden"
                           " && (document.getElementById('posts-title') || {}).textContent === t[0].toUpperCase() + t.slice(1)", arg=tab)   # drawn on the hashchange, after the address changes
    return page.locator("#postList .post-row", has_text=has_text).first


def test_ask_claude_on_an_approved_post_says_it_is_locked_and_changes_nothing(studio):
    page, errors = studio
    listed(page, "Approved", "approved").click()
    page.wait_for_function("() => document.querySelector('#status').innerText.includes('Approved')")
    page.wait_for_selector("#assistEmpty:not([hidden])")
    empty = page.locator("#assistEmpty").inner_text()
    assert "The text is locked. Back to draft, in the top bar, unlocks it." in empty
    assert "Audit this post" in empty and "sharper hook" not in empty.lower()
    assert "Claude can audit it or advise" in page.locator("#askHint").inner_text()
    before = page.locator(".li-body").inner_text()
    page.fill("#askText", "Write a sharper hook")
    page.keyboard.press("Enter")
    page.wait_for_selector("#messages .msg.claude")
    assert "locked" in page.locator("#messages .msg.claude").last.inner_text()
    assert page.locator(".li-body").inner_text() == before and page.locator(".msg-note").count() == 0
    page.wait_for_timeout(300)
    assert page.evaluate("document.activeElement.id") == "askText"
    page.keyboard.press("ArrowUp")                                      # the last message, back in the empty box
    assert page.input_value("#askText") == "Write a sharper hook"
    page.fill("#askText", "")
    assert errors == []


def test_settings_names_the_account_and_opens_at_a_panel(studio):
    page, errors = studio
    page.evaluate("location.hash = '#~settings-health'")
    page.wait_for_selector("#settings-claude")
    page.wait_for_function("() => document.activeElement && document.activeElement.id === 'settings-health-title'")
    assert "signed in as you@example.com (Max)" in page.locator("#settings-claude").inner_text()
    ids = page.eval_on_selector_all("#settingsPage section.panel", "(all) => all.map((s) => s.id)")
    assert ids == [f"settings-{i}" for i in ("claude", "publishing", "posting", "chatgpt", "gemini", "profile", "style", "appearance", "backup",
                                             "health", "runs", "app")]
    # The Model is a dropdown of the studio's list, on the demo's model
    assert page.eval_on_selector("#claude-model", "(s) => [s.tagName, s.value]") == ["SELECT", "sonnet"]
    assert page.locator("#claude-model option").all_inner_texts() == ["Account default", "Sonnet", "Opus", "Haiku"]
    assert page.locator("#claude-model-hint").inner_text() == "Uses less of your limit"
    assert errors == []


def head_of(page):
    """The open post's head and first comment, as the preview shows them (read even while the post page is hidden)."""
    return page.evaluate("""() => {
      const card = document.querySelector('#postPage .li-card');
      const text = (sel) => (card.querySelector(sel) || {}).textContent;
      const img = card.querySelector('.li-head .li-avatar img');
      return { name: text('.li-head [data-who="name"]'), headline: text('.li-head [data-who="headline"]'),
        avatar: text('.li-head .li-avatar'), photo: img ? img.getAttribute('src') : null,
        comment: text('.li-comment [data-who="comment"]'), commentPhoto: !!card.querySelector('.li-comment .li-avatar img') };
    }""")


def open_draft(page):
    listed(page, "On 14 March").click()
    page.wait_for_selector("#postPage .li-card .li-head [data-who='name']")


def test_with_no_profile_the_preview_says_you_and_your_headline(studio):
    page, errors = studio
    open_draft(page)
    assert head_of(page) == {"name": "You", "headline": "Your headline", "avatar": "You", "photo": None,
                             "comment": "You · first comment", "commentPhoto": False}
    assert errors == []


def test_a_name_headline_and_photo_saved_in_settings_show_in_the_open_post_at_once(studio):
    page, errors = studio
    open_draft(page)
    page.evaluate("location.hash = '#~settings-profile'")
    page.wait_for_function("() => document.activeElement && document.activeElement.id === 'settings-profile-title'")
    page.fill("#profile-name", "Asha Rao")
    page.fill("#profile-headline", "Makes tiny tools for writers")
    assert page.locator("#settings-profile .li-who b").inner_text() == "Asha Rao"     # its own preview follows the typing
    page.click("#settings-profile [data-keep='profile-save']")
    page.wait_for_function("() => document.querySelector('#postPage .li-head [data-who=\"name\"]').textContent === 'Asha Rao'")
    page.set_input_files("#settings-profile input[type=file]", files=[{"name": "me.png", "mimeType": "image/png", "buffer": PNG}])
    page.wait_for_selector("#settings-profile [data-keep='profile-remove']")
    shown = head_of(page)                                    # the post page, still hidden: drawn again already
    assert (shown["name"], shown["headline"], shown["comment"]) == ("Asha Rao", "Makes tiny tools for writers", "Asha Rao · first comment")
    assert shown["photo"].startswith("/api/profile/photo?v=") and shown["commentPhoto"]
    open_draft(page)
    assert page.locator("#postPage .li-head [data-who='name']").inner_text() == "Asha Rao"
    page.evaluate("location.hash = '#~settings-profile'")    # back as it was, for the tests after this one
    page.click("#settings-profile [data-keep='profile-remove']")
    page.wait_for_function("() => !document.querySelector('#settings-profile [data-keep=\"profile-remove\"]')")
    assert page.evaluate("document.activeElement.dataset.keep") == "profile-photo"
    page.fill("#profile-name", "")
    page.fill("#profile-headline", "")
    page.click("#settings-profile [data-keep='profile-save']")
    page.wait_for_function("() => document.querySelector('#postPage .li-head [data-who=\"name\"]').textContent === 'You'")
    assert head_of(page)["avatar"] == "You" and head_of(page)["photo"] is None
    assert errors == []


def test_schedule_shows_coming_up_then_this_month_and_no_getting_set_up_once_every_step_is_done(studio):
    page, errors = studio
    page.evaluate("location.hash = '#~schedule'")
    page.wait_for_selector("#schedulePage #coming-up")
    titles = page.eval_on_selector_all("#schedulePage .section-title h2", "(all) => all.map((t) => t.textContent)")
    assert titles == ["This month"]                                            # no week plan
    assert page.evaluate("() => !!(document.querySelector('#coming-up').compareDocumentPosition("
                         "document.querySelector('#schedulePage .section-title')) & Node.DOCUMENT_POSITION_FOLLOWING)")
    assert "Getting set up" not in page.locator("#schedulePage").inner_text()
    assert "the studio asks Publora whether it went out" in page.locator("#topLede").inner_text()   # the page's sentence, at its top
    assert errors == []


def test_the_guides_pictures_follow_the_theme_and_its_editor_fits_its_text(studio):
    page, errors = studio
    if not list((ROOT / "app" / "static" / "guide").glob("*.webp")):
        pytest.skip("no pictures taken yet (dev/guide_shots.py)")
    page.click("#goGuide")
    frame = page.locator("#guidePage .step-demo .shot-frame").first
    frame.wait_for()
    shown = lambda: frame.evaluate("(f) => [...f.querySelectorAll('img')].find((i) => getComputedStyle(i).display !== 'none').src")  # noqa: E731
    first = shown()
    page.click("#themeBtn")
    assert shown() != first and ("-dark." in shown()) != ("-dark." in first)
    page.click("#themeBtn")
    frame.click()                                                        # a click shows it large, in the wide dialog
    page.wait_for_selector("dialog[open].wide img")
    page.keyboard.press("Escape")
    fits = page.locator("#guide-try textarea").evaluate("(t) => t.scrollHeight <= t.clientHeight + 4 && t.clientHeight > 100")
    assert fits
    assert errors == []


def test_post_style_saved_in_settings_is_a_posts_style_and_its_restyle_waits_beside_the_post(studio):
    page, errors = studio
    page.evaluate("location.hash = '#~settings-style'")
    page.wait_for_function("() => document.activeElement && document.activeElement.id === 'settings-style-title'")
    hook = page.locator("#style-default-hook")
    assert hook.get_attribute("aria-valuetext") == "Catchy"
    hook.focus()
    page.keyboard.press("ArrowRight")                                   # one step on from Catchy
    assert hook.get_attribute("aria-valuetext") == "Bold" and page.locator("#settings-style .slider-now").first.inner_text() == "Bold"
    with page.expect_response(lambda r: r.url.endswith("/api/style") and r.request.method == "POST"):
        page.click("#settings-style [data-keep='style-save']")       # saved before the post is opened
    page.wait_for_function("() => document.activeElement && document.activeElement.dataset.keep === 'style-save'")
    # Back on a post opened before, its last view shows at once: the post as it is now (its style from the new default)
    # comes a moment later, and Style is pressed once it has (4 Nov 2026: about one run in three read the old one).
    with page.expect_response(lambda r: "/api/post/" in r.url and r.request.method == "GET"):
        open_draft(page)
    page.click("#styleBtn")
    page.wait_for_selector("#stylePanel:not([hidden])")
    assert page.evaluate("document.activeElement.id") == "post-style-hook"
    assert page.locator("#post-style-hook").input_value() == "5"         # the default, as Settings has it now
    assert page.locator("#stylePanel .style-whose").inner_text() == "Your default, from Settings › Post style"
    page.keyboard.press("Escape")
    assert page.locator("#stylePanel").is_hidden() and page.evaluate("document.activeElement.id") == "styleBtn"
    page.click("#styleBtn")
    page.wait_for_selector("#stylePanel:not([hidden])")
    page.click("#stylePanel [data-act='restyle']")
    page.wait_for_selector("#postPage [data-restyle]")
    assert page.locator("#postPage [data-restyle]").inner_text() == "Hook bold, tone human, one emoji."     # Layout plain: no "in sections"
    page.locator("#postPage .card", has_text="Revised version").get_by_role("button", name="Discard").click()
    page.wait_for_function("() => !document.querySelector('#postPage [data-restyle]')")
    page.evaluate("location.hash = '#~settings-style'")                # the studio's default again, for any test after this
    page.wait_for_function("() => document.activeElement && document.activeElement.id === 'settings-style-title'")
    page.click("#settings-style [data-keep='style-studio']")
    page.click("#settings-style [data-keep='style-save']")
    page.wait_for_function("() => document.querySelector('#style-default-hook').getAttribute('aria-valuetext') === 'Catchy'")
    assert errors == []


def test_each_tabs_page_says_how_many_and_posts_in_the_sidebar_says_none(studio):
    page, errors = studio
    statuses = page.evaluate("fetch('/api/state').then((r) => r.json()).then((s) => s.posts.map((p) => p.status))")
    drafts = statuses.count("draft")
    listed(page, "", "drafts")
    assert page.locator("#posts-said").inner_text().startswith(f"{drafts} draft{'' if drafts == 1 else 's'}, best first")
    listed(page, "", "approved")                 # the demo queues nothing before this test: approved is not queued
    assert page.locator("#posts-said").inner_text() == "1 approved post, waiting for you to queue or schedule it."
    assert page.locator("#postsLabel").text_content() == "Posts"           # the heading counts nothing
    assert page.locator("#postList ol").get_attribute("aria-label") == "Approved"
    assert errors == []


STATE = "fetch('/api/state').then((r) => r.json()).then((s) => s.posts)"


def test_add_to_queue_takes_the_next_free_posting_time_and_coming_up_and_settings_show_the_queue(studio):
    """The demo's approved post, queued with one press: no dialog, and with free posting days inside the window it goes
    to (the stand-in) Publora at once, on a Tuesday, Wednesday or Thursday morning. A draft has Approve only and Approve
    and queue; Coming up lists the post at Publora and the free posting times; Settings › Posting times has a row a day."""
    page, errors = studio
    draft = next(p for p in page.evaluate(STATE) if p["status"] == "draft")
    page.evaluate("(mark) => { location.hash = mark; }", f"#post-{draft['id']}")
    page.wait_for_selector('#topActions [data-act="queue"]')
    assert page.locator("#topActions button").all_inner_texts() == ["Post now…", "Approve only", "Approve and queue"]
    approved = next(p for p in page.evaluate(STATE) if p["status"] == "approved" and not p["queued"])
    page.evaluate("(mark) => { location.hash = mark; }", f"#post-{approved['id']}")
    page.wait_for_selector('#topActions [data-act="schedule"]')
    assert page.locator("#topActions button").all_inner_texts() == ["Back to draft", "Post now…", "Schedule…", "Add to queue"]
    assert "Add to queue gives it your next free posting time (Tue 8:00 am, Wed 9:30 am and Thu 8:00 am)" in \
        page.locator("#postPage .notice").inner_text()
    page.click('#topActions [data-act="queue"]')
    page.wait_for_function("() => document.querySelector('#status').innerText.startsWith('Scheduled')")
    assert page.locator("dialog[open]").count() == 0
    assert re.fullmatch(r"Scheduled · (Tue|Wed|Thu) \d{1,2} [A-Z][a-z]{2}, (8:00|9:30) am", page.locator("#status").inner_text().strip())
    page.evaluate("() => { location.hash = '#~schedule'; }")
    page.locator("#coming-up .coming-row.publora", has_text=approved["first"]).wait_for()   # drawn again with it at Publora
    assert page.locator("#coming-up .coming-row.free").count() >= 1
    page.evaluate("() => { location.hash = '#~settings-posting'; }")
    page.wait_for_selector("#settings-posting .posting-row")
    assert page.locator("#settings-posting .posting-row").count() == 7
    assert [page.locator(f"#posting-{d}").is_checked() for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")] == \
        [False, True, True, True, False, False, False]
    assert errors == []


def test_the_setup_screen_says_what_it_found_and_finds_it_again(studio):
    """The setup screen (Settings › Change folders), on the demo's own made-up places: "Found by itself" beside each folder
    found on this PC while its box holds it, nothing beside the program the demo names; a box emptied offers Find it,
    which puts the found one back. Nothing is saved (the demo keeps its folders)."""
    page, errors = studio
    page.evaluate("location.hash = '#~setup'")
    page.wait_for_selector("#path-skills_dir")
    chip = lambda key: page.locator(f'[data-found="{key}"]')  # noqa: E731
    assert [chip("skills_dir").is_visible(), chip("skills_dir").inner_text(), chip("claude_config_dir").inner_text()] ==         [True, "Found by itself", "Found by itself"]
    assert chip("claude_bin").is_visible() is False                     # the demo names Python as the program: not found here
    found = page.input_value("#path-skills_dir")
    page.fill("#path-skills_dir", "")
    assert [page.locator('[data-find="skills_dir"]').is_visible(), chip("skills_dir").is_visible()] == [True, False]
    page.locator('[data-find="skills_dir"]').click()
    assert [page.input_value("#path-skills_dir"), chip("skills_dir").inner_text(), page.locator('[data-find="skills_dir"]').is_visible()] ==         [found, "Found by itself", False]
    page.evaluate("location.hash = '#~settings'")
    page.wait_for_selector("#settings-claude")
    assert errors == []


def test_the_apify_key_in_settings_is_asked_of_apify_and_never_shown(studio):
    """Settings › Publishing's Apify key, on the demo's stand-in Apify (last in this file: the demo keeps it after): a
    key it refuses is said and the box marked; the demo's key is kept, Settings then says post links can be fetched,
    and it shows in its box as dots, the eye showing it once a warning has been read; the Publora key the same way."""
    page, errors = studio
    page.evaluate("location.hash = '#~settings-publishing'")
    page.wait_for_selector("#apify-key")
    publishing = page.locator("#settings-publishing")
    assert "Not set: paste post text instead of links" in publishing.inner_text()
    # a key's box is plain text drawn as dots, never a password box: Chrome offers to save a password box's value, and
    # did when the eye showed one (the owner's word, 18 Nov 2026)
    assert page.eval_on_selector("#apify-key", MASK) == ["text", "disc", "off"]
    assert page.locator("input[type=password]").count() == 0
    page.fill("#apify-key", "apify_api_" + "wrong" * 8)
    page.locator('[data-keep="apify-save"]').click()
    page.wait_for_selector("#apify-key[aria-invalid=true]")
    assert "Apify didn't take that key" in publishing.inner_text()
    demo_key = "apify_api_" + "demo" * 9      # dev/demo_server.py's DEMO_APIFY_KEY, made up
    page.fill("#apify-key", demo_key)
    page.locator('[data-keep="apify-save"]').click()
    page.wait_for_function("() => document.querySelector('#settings-publishing').innerText.includes('Set: post links can be fetched')")
    page.wait_for_function(f"() => document.querySelector('#apify-key').value === '{demo_key}'")
    assert [page.eval_on_selector("#apify-key", MASK), page.get_attribute("#apify-key", "aria-invalid")] == [["text", "disc", "off"], None]
    assert demo_key not in page.content()                                # in its box only, never in the page's text
    # the eye (the owner's word, 18 Nov 2026): it asks first, saying what showing the key risks; shows; hides at once
    eye = page.locator('[data-eye="apify-eye"]')
    eye.click()
    page.wait_for_selector("#dialog h2")
    assert [page.locator("#dialog h2").inner_text(), page.locator("#dialog p").inner_text().startswith("Anyone who can see your screen"),
            page.evaluate("document.activeElement.textContent")] == ["Show your Apify key?", True, "Keep it hidden"]
    page.locator("#dialog").get_by_role("button", name="Keep it hidden").click()
    assert page.eval_on_selector("#apify-key", MASK) == ["text", "disc", "off"]
    eye.click()
    page.locator("#dialog").get_by_role("button", name="Show it").click()
    assert [page.eval_on_selector("#apify-key", MASK), eye.get_attribute("aria-pressed"), eye.get_attribute("aria-label")] == \
        [["text", "none", "off"], "true", "Hide the Apify key"]
    eye.click()
    assert [page.eval_on_selector("#apify-key", MASK), page.locator("#dialog").is_visible()] == [["text", "disc", "off"], False]
    # the Publora key as the skills' .env holds it: dots, the eye the same way, and changed here (the owner's word, 18 Nov
    # 2026: "make this changeable too"), asked of the demo's stand-in Publora first
    assert [page.eval_on_selector("#publora-key", MASK), page.eval_on_selector("#publora-key", "(el) => [el.readOnly, el.value]")] == \
        [["text", "disc", "off"], [False, "sk_demo"]]
    page.locator('[data-eye="publora-eye"]').click()
    page.locator("#dialog").get_by_role("button", name="Show it").click()
    assert page.eval_on_selector("#publora-key", MASK) == ["text", "none", "off"]
    page.fill("#publora-key", "sk_live_" + "c3" * 12)                     # one Publora refuses: said, the box marked
    page.locator('[data-keep="publora-save"]').click()
    page.wait_for_selector("#publora-key[aria-invalid=true]")
    assert "Publora didn't take that key" in page.locator("#publora-key-said").inner_text()
    elsewhere = "sk_demo_elsewhere_" + "d4" * 6                            # taken, for an account with another channel
    page.fill("#publora-key", elsewhere)
    page.locator('[data-keep="publora-save"]').click()
    page.wait_for_selector("#publora-key-said .result.warn")
    page.eval_on_selector("#publora-key", "(el) => el.setAttribute('data-before', '')")   # Settings drawn afresh: the warning
    page.evaluate("location.hash = '#~schedule'")                                         # stays, to be read
    page.wait_for_function("() => location.hash === '#~schedule'")
    page.evaluate("location.hash = '#~settings-publishing'")
    page.wait_for_selector("#publora-key:not([data-before])")
    page.wait_for_selector("#publora-key-said .result.warn")
    said = page.locator("#publora-key-said").inner_text()
    assert [page.input_value("#publora-key") == elsewhere, "Saved: Publora took the key" in said, "no channel linkedin-demo" in said,
            "linkedin-elsewhere" in said] == [True, True, True, True]
    page.fill("#publora-key", "sk_demo")                                    # the demo's own back, as it was
    page.locator('[data-keep="publora-save"]').click()
    page.wait_for_selector("#publora-key-said .result.ok")
    assert [page.input_value("#publora-key"), page.get_attribute("#publora-key", "aria-invalid")] == ["sk_demo", None]
    assert page.locator("input[type=password]").count() == 0
    # under the key, the month as Apify says it, in the owner's other studios' own words
    page.wait_for_selector("#apify-month")
    assert re.fullmatch(r"Apify this month: \$0\.42 of \$5 used, \$4\.58 left, renews 5 Dec \(as of \d+ \w{3}, \d+:\d\d [ap]m\)\.",
                        page.locator("#apify-month").inner_text())
    assert errors == []
