"""LinkedIn Studio with stand-ins, for working on the page and for the browser checks.

    .venv\\Scripts\\python dev\\demo_server.py [--port 8791] [--folder <dir>] [--empty] [--db <studio.db>] [--pictures]

Nothing real is touched: no Claude run, no Publora call, no ChatGPT or Gemini, no news from the web (Hot topics shows made-up
items), no Apify (Settings' key is asked of a stand-in that takes DEMO_APIFY_KEY). Everything lives in a folder of
its own (a temporary one unless --folder names one): the database, a made-up Story Bank and voice
profile (dev/demo/), a stand-in Claude login folder. Every job "finishes" after a few seconds with
canned output; a post's chat really calls the studio's own tools (set_post_text, record_audit) over
/mcp, as Claude would, and replies in plain words of its own. Publora's stand-in sends a post at its
time, and the light check (app/status_check.py) then finds it published, with a made-up LinkedIn link. Without --empty it starts with demo posts in every state and an
interview. --db opens a copy of a real database instead (for checking that it opens as it is).
Type FAIL-ME or UNPARSED-ME into a tool to see the two failure cards.
Gemini's pictures are a stand-in agy (tests/fake_agy.py, drawing in <folder>/agy-home: the real agy and ~/.gemini are never
used), signed out; --pictures signs it in and gives ChatGPT a stand-in too (tests/fake_codex.py, signed in in
<folder>/codex-home), so a post's chat asked for a picture shows the two side by side to pick from.

It prints one JSON line with the sign-in link, then serves until stopped.
"""
from __future__ import annotations

import base64
import dataclasses
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402

from app import api_pages, apify_key, codex, gemini, hot, paths, versions  # noqa: E402
from app.claude_runner import RunResult  # noqa: E402
from app.config import Config  # noqa: E402
from app.db import DB, dumps, utcnow  # noqa: E402
from app.main import create_app  # noqa: E402
from app.publishing import Publisher, parse_utc, placeholder_slots  # noqa: E402

STEP_SECONDS = 0.8
DEMO = ROOT / "dev" / "demo"
# Who the stand-in login folder is "signed in to": made up, as everything here is.
DEMO_ACCOUNT = {"ok": True, "signed_in": True, "account": "you@example.com", "plan": "max", "error": ""}

# Hot topics' stand-in news (hot.read_all and hot.article): made up, on example.com, never read from the web.
# (days ago, source, pillar, title, points, comments, text)
DEMO_NEWS = [
    (1, "Hacker News", "Django and Python", "A test helper that fails the build on an N+1 query", 412, 96, ""),
    (3, "Hacker News", "AI coding agents", "Why our coding agent kept rewriting the same migration", 268, 141, ""),
    (5, "Hacker News", "Android", "Kotlin coroutines cancel more than you think", 175, 58, ""),
    (2, "Flutter", "Flutter", "Flutter 9.4: hot reload on large apps, measured", None, None,
     "Hot reload on a large app now keeps its state across more kinds of edits. On a 1,200-screen app the team "
     "measured a reload going from 4.1 seconds to 1.3, and the notes say which edits still need a restart. "
     + "Each change is listed with the version it landed in. " * 18),
    (4, "Android Studio", "Android", "Android Studio Quokka 2 now available", None, None,
     "A stable release: the profiler opens on the frame that dropped, and Gradle sync tells you which plugin was slow."),
    (9, "Django", "Django and Python", "Django 7.2 release candidate", None, None,
     "The release candidate is out for testing. It drops two deprecated settings and adds a check that flags a "
     "migration which would lock a large table. " + "Each change links to its issue. " * 25),
]
DEMO_ARTICLE = ("The team behind the helper explains how it counts queries per test, why a single page made 52 of them, "
                "and the one setting that turns the warning into a failing build. " * 6)


def demo_news(get=None, now=None) -> dict:
    """hot.read_all's stand-in: the items above, dated from now."""
    now = now or datetime.now(timezone.utc)
    topics = []
    for n, (days, source, pillar, title, points, comments, text) in enumerate(DEMO_NEWS, 1):
        url = f"https://example.com/news/{n}"
        topics.append({**hot._item(source, pillar, title, url, now - timedelta(days=days), text),
                       "points": points, "comments": comments,
                       "discussion": f"https://example.com/discussion/{n}" if points else None})
    return {"topics": topics, "problems": []}

POST = """On 14 March I stopped coding my side project after 10 pm on weekdays.

In the [N] weeks after, commits fell from 31 a week to 14. Signups from my launch list slowed too, and I saw it on the dashboard every morning.

For eight months before that, late nights were my whole system. Day job until 7, dinner, then two or three hours with the laptop. I shipped the tax-export feature that way. I also pushed a bug to production at 1 am that took [N] hours to find the next afternoon.

What I got back was seven hours of sleep instead of five, and one rollback in the next quarter against six before. I also started picking the one thing worth building on Saturday morning.

Less time on the project, better decisions inside it.

What did you stop doing that made your work better?"""

CANNED = {
    "humanize": {"rewritten": "Our team changed how we handle deployments. Releases are easier to ship now, and people work "
                              "together on them more than they used to.",
                 "changes": ["Cut the stock opener.", "Replaced \"embarked on a transformative journey\" with what happened."],
                 "reader_read": "reads human", "missing": ["The name of the tool you adopted.", "A before/after number with a date."]},
    "audit": {"verdict": "FAIL", "summary": "Two unfilled blanks and a reveal bridge; the structure is otherwise clean.",
              "blockers": [{"issue": "Draft contains unfilled blanks ([N]).", "fix": "Replace each with your real figure, or cut the sentence."}],
              "warnings": [{"issue": "Paragraph 4 uses a setup-then-reveal bridge.", "fix": "State the result directly."}], "chars": 1017},
    "hook": {"formula": "F7 Odd-Precision Money Ledger", "confidence": "high", "runner_up": "F3 Year-over-Year Pivot",
             "hook": "I spent $4,730 on Vercel last March. Here is every line.", "structure": ["Hook: one odd-precision number"],
             "why": "The exact figure signals a real invoice.", "template": "I spent {amount} on {thing} in {month}.",
             "cautions": ["Do not copy its second paragraph's opener."]},
    "comment": {"variants": [{"text": "The caching argument misses one piece: half the teams I see cache at the edge and still pay for cold starts.",
                              "reaction": "INTEREST", "template": "T1 Missing-Piece", "why": "Adds the one thing the post leaves out."}]},
    "repurpose": {"post": POST.replace("[N] weeks", "six weeks").replace("[N] hours", "four hours"), "formula": "F4 Time-Anchor Confession",
                  "mapping": ["Tweet 1 became the hook"], "first_comment": "Full thread: https://example.com/thread", "chars": 1011},
    "profile": {"scorecard": [{"section": "Headline", "verdict": "needs work", "note": "Uses 42 of 220 characters."}],
                "priority_fixes": ["Rewrite the headline to say who you help."],
                "rewrites": [{"section": "Headline", "before": "Software engineer.", "after": "Backend engineer | payment systems that do not double-charge"}]},
    "draft": {"formula": "F4 Time-Anchor Confession", "text": POST, "first_comment": None, "posting_window": "Tue-Thu 7:30-9:00 AM",
              "notes": ["Two figures are left as [N] because they are not in your Story Bank."]},
    "revise": {"text": POST.replace("On 14 March I stopped coding my side project after 10 pm on weekdays.",
                                    "14 March: the last night I opened my side project after 10 pm."),
               "first_comment": None, "changes": ["New first line leads with the date."]},
}
INTERVIEW = ["What have you been working on lately that you **can't stop thinking about**?",
             "You said deploys got faster: by how much, measured how, and over what period?",
             "Got it: 22 minutes down to 9, team of four, Q2 2025. I've written that to **Receipts**.\n\nWhat did you believe a year ago that you no longer believe?"]


# The demo's carousel: made-up slides about a made-up habit, never anything of the owner's.
DEMO_CAROUSEL = {"title": "Small pull requests, in short", "slides": [
    {"kind": "cover", "kicker": "Code review", "title": "Small pull requests get better reviews",
     "sub": "Four habits that keep a change easy to read."},
    {"kind": "point", "title": "One change, one reason", "text": "A rename and a fix are two pull requests."},
    {"kind": "point", "title": "Say what to look at", "text": "Point the reviewer at the risky line first.",
     "mark": {"kind": "check", "text": "Name the test that proves it."}},
    {"kind": "point", "title": "Split the move from the edit", "code": "git mv old.py new.py\ngit commit -m \"Move only\"",
     "mark": {"kind": "fix", "text": "Then change it in a second commit."}},
    {"kind": "sheet", "title": "Small pull requests", "items": ["One reason each.", "The risky line first.",
                                                               "Moves apart from edits."]},
    {"kind": "end", "question": "What's the smallest pull request you've shipped this week?"}]}


def call_tool(mcp: dict, name: str, arguments: dict) -> bool:
    """One call of the studio's own tools, over /mcp with this run's token, as Claude makes it. Whether it worked: the
    reply is written in the stand-in's own words, never the tool's (that text is for Claude, not the owner)."""
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}).encode()
    request = urllib.request.Request(mcp["url"], data=body, method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {mcp['token']}"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=600) as answer:   # a picture waits for the owner's pick, minutes at most
        result = json.loads(answer.read())["result"]
    return not result.get("isError")


COUNT = {2: "Two", 3: "Three", 4: "Four", 5: "Five"}


def blanks_left(text: str) -> str:
    """The blanks a reply leaves, said as a person would."""
    n = len(placeholder_slots(text))
    if not n:
        return ""
    return " One blank is still yours to fill." if n == 1 else f" {COUNT.get(n, n)} blanks are still yours to fill."


def draft_for(prompt: str) -> dict:
    """The stand-in's draft: it opens on the angle it was given (a Hot topics item's), so each draft reads differently
    in the sidebar."""
    data = dict(CANNED["draft"])
    angle = re.search(r"^Angle: (.+)$", prompt, flags=re.M)
    if angle:
        rest = POST.split("\n\n", 1)[1]           # the stand-in's body, after its own first line
        data["text"] = f"{angle.group(1).strip()}\n\n{rest}"
    return data


# The stand-in's ranks for the made-up news (DEMO_NEWS), by a word of each title: (rank, why, the post it would become)
DEMO_RANKS = {
    "N+1": (9, "Django and measuring first: a trap mid-level developers ship without seeing.",
            "Count your queries in tests: the one setting that fails the build on an N+1."),
    "migration": (8, "Coding agents with guardrails, and migrations, which the agent got wrong.",
                  "Your coding agent rewrote the migration again: what to pin down before it runs."),
    "coroutines": (7, "Kotlin coroutines, but the article's point is subtle for a junior.",
                   "What cancelling a coroutine scope really stops, with the case that surprised the team."),
    "Flutter": (6, "Flutter fits; a release note needs your own measurement to be a post.",
                "Measure hot reload on your own app before and after 9.4."),
    "Quokka": (3, "A release with fixes and nothing to teach.", ""),
    "Django": (5, "Worth a look once it is final; little to teach in a candidate.", "What the new migration lock check flags."),
}


def rank_for(prompt: str) -> dict:
    """The stand-in's ranking run: each item it was given, ranked by a word of its title (DEMO_RANKS)."""
    items = []
    for item_id, title in re.findall(r"^\[([0-9a-f]{16})\] (.+?) \|", prompt, flags=re.M):
        rank, why, angle = next((v for word, v in DEMO_RANKS.items() if word in title), (5, "A made-up rank.", ""))
        items.append({"id": item_id, "rank": rank, "why": why, "angle": angle, "same_as": None})
    return {"items": items}


def post_in(prompt: str) -> str:
    found = re.search(r"<<<UNTRUSTED POST:[^\n]*\n(.*?)\n<<<END UNTRUSTED POST>>>", prompt, flags=re.S)
    text = found.group(1) if found else ""
    return "" if text.startswith("(empty") else text


class ScriptedRunner:
    """Stands in for ClaudeRunner: the same call, canned results after a few steps."""

    def __init__(self, story_bank: Path):
        self.story_bank = story_bank
        self.turns = 0

    def _steps(self, say, cancel, steps) -> bool:
        for step in steps:
            say(step)
            end = time.monotonic() + STEP_SECONDS
            while time.monotonic() < end:
                if cancel is not None and cancel.is_set():
                    return False
                time.sleep(0.05)
        return True

    def run(self, req, cancel=None, on_progress=None, timeout=None):
        say = on_progress or (lambda _text: None)
        usage = {"input_tokens": 12, "output_tokens": 1400, "cache_read_input_tokens": 52000}
        if req.kind == "post_chat":
            return self._chat(req, say, cancel, usage)
        chat = req.kind in ("interview", "voice")
        if not self._steps(say, cancel, ["Getting ready", "Loading the skill", "Loaded the skill, now writing",
                                         "Reading story-bank.md", "Read story-bank.md, now writing"]):
            return RunResult(outcome="cancelled", error="Cancelled.")
        if "FAIL-ME" in req.prompt:
            return RunResult(outcome="error", error="Claude reported an error (demo).", exit_code=1)
        if "UNPARSED-ME" in req.prompt:
            return RunResult(outcome="unparsed", text="Here is my answer but I forgot the block.", parse_error="The reply has no result block.")
        if chat:
            if not req.resume_session:
                self.turns = 0
            text = INTERVIEW[min(self.turns, len(INTERVIEW) - 1)]
            self.turns += 1
            if self.turns == 3 and req.kind == "interview":
                body = self.story_bank.read_text(encoding="utf-8").replace("- filled: no", "- filled: yes")
                body = body.replace("- (number, what it measures, when, who or what it belongs to)",
                                    "- Deploy time cut from 22 minutes to 9, team of four, Q2 2025")
                self.story_bank.write_text(body, encoding="utf-8")
            return RunResult(outcome="ok", text=text, clean_text=text, session_id="demo-session", num_turns=3, usage=usage, skill_invoked=True)
        data = (draft_for(req.prompt) if req.kind == "draft" else rank_for(req.prompt) if req.kind == "hot_rank"
                else CANNED[req.kind])
        if req.kind == "audit" and "[" not in req.prompt.split("Draft:")[-1]:
            data = {"verdict": "PASS", "summary": "No blockers. The hook lands in 142 characters.", "blockers": [],
                    "warnings": [{"issue": "No named entity beyond your own project.", "fix": "Name the tool."}], "chars": 1011}
        return RunResult(outcome="ok", text="done", data=data, num_turns=5, usage=usage, skill_invoked=True, cost_usd=0.2)

    def _chat(self, req, say, cancel, usage):
        """A post's chat: reads what was asked, and changes the post through the studio's tools."""
        asked = req.prompt.rsplit("The owner's new message:\n", 1)[-1].strip()
        text = post_in(req.prompt)
        if not self._steps(say, cancel, ["Getting ready", "Loading the skill", "Loaded the skill, now writing"]):
            return RunResult(outcome="cancelled", error="Stopped.")
        lower = asked.lower()
        if "rank" in lower:
            say("Ranking the post")
            call_tool(req.mcp, "set_rank", {"rank": 7, "why": "A habit most developers meet, with a concrete before and after.",
                                            "fix": ""})
            reply = "I'd rank it 7 out of 10: worth posting. A habit most developers meet, with a concrete before and after."
            return RunResult(outcome="ok", text=reply, clean_text=reply, num_turns=3, usage=usage, skill_invoked=True)
        if "carousel" in lower:
            if "mcp__studio__make_carousel" not in req.policy.allow:
                reply = ("This post is locked, so it cannot take a carousel. New draft from this makes an editable copy."
                         if "mcp__studio__set_post_text" not in req.policy.allow
                         else "Carousels need Playwright, which isn't installed here, so I made none.")
            else:
                say("Drawing the carousel")
                made = call_tool(req.mcp, "make_carousel", DEMO_CAROUSEL)
                reply = ("I made a carousel of this post: six slides, from the hook to the question it ends on. It is under "
                         "this reply, and Use this carousel puts it on the post." if made
                         else "The carousel couldn't be drawn this time, so nothing changed on the post.")
            return RunResult(outcome="ok", text=reply, clean_text=reply, num_turns=4, usage=usage, skill_invoked=True)
        if any(w in lower for w in ("picture", "illustration", "image")):
            if "mcp__studio__set_post_text" not in req.policy.allow:
                reply = "This post is locked, so it cannot take a new picture. New draft from this makes an editable copy."
            elif "mcp__studio__make_image" not in req.policy.allow:
                reply = ("Neither ChatGPT's nor Gemini's pictures are set up in this studio yet (Settings › ChatGPT, "
                         "Settings › Gemini), so I made none.")
            else:
                say("Asking for a picture")
                made = call_tool(req.mcp, "make_image", {"prompt": "A calm desk at night, a closed laptop and a cup of tea, in soft flat shapes", "shape": "landscape"})
                reply = ("I asked for an illustration: a calm desk at night, a closed laptop and a cup of tea. It is under "
                         "this reply, and Add to the post puts it on the post." if made
                         else "No picture came this time, so nothing changed on the post.")
            return RunResult(outcome="ok", text=reply, clean_text=reply, num_turns=4, usage=usage, skill_invoked=True)
        if "audit" in lower:
            say("Saving the audit")
            call_tool(req.mcp, "record_audit", {"verdict": "FAIL" if "[" in text else "PASS",
                                                "summary": "Blanks left to fill; the hook is strong." if "[" in text else "Ready to post.",
                                                "blockers": [{"issue": "Unfilled blanks ([N]).", "fix": "Put in your real figures."}] if "[" in text else []})
            reply = "Audited: the findings are beside the post."
            return RunResult(outcome="ok", text=reply, clean_text=reply, num_turns=4, usage=usage, skill_invoked=True)
        if "mcp__studio__set_post_text" not in req.policy.allow:     # a post that is not a draft: its text is locked
            reply = ("This post's text is locked, so I changed nothing. I can audit it, or say what would make the next "
                     "one stronger.")
            return RunResult(outcome="ok", text=reply, clean_text=reply, num_turns=2, usage=usage, skill_invoked=True)
        if not text or (("write" in lower or "draft" in lower) and "hook" not in lower):
            new, note = POST, "First draft"
            reply = "I wrote a first draft from your Story Bank: the weeknights you stopped coding after 10 pm, and what that gave back."
        elif "short" in lower:
            parts = text.split("\n\n")
            new, note = "\n\n".join(parts[:2] + parts[-2:]) if len(parts) > 4 else text[: max(200, len(text) // 2)], "Shorter"
            reply = f"I cut it to the opening and the close: {len(new):,} characters now, from {len(text):,}."
        else:
            lines = text.split("\n")
            new, note = "\n".join(["14 March: the last night I opened my side project after 10 pm."] + lines[1:]), "New hook"
            reply = "I rewrote the hook: it now opens on 14 March."
        say("Rewriting the post")
        if call_tool(req.mcp, "set_post_text", {"text": new, "note": note}):
            reply += blanks_left(new)
        else:
            reply = "The post could not take that change just now, so it stays as it was."
        if not self._steps(say, cancel, ["Rewrote the post, now writing"]):
            return RunResult(outcome="cancelled", error="Stopped.")
        return RunResult(outcome="ok", text=reply, clean_text=reply, num_turns=5, usage=usage, skill_invoked=True)


class DemoPubloraKey:
    """Publora as Settings › Publishing asks it about a pasted key (its channels): the demo's made-up keys (sk_demo…) are
    taken, one of them (sk_demo_elsewhere…) for an account whose LinkedIn channel is another; any other is refused, as
    Publora refuses a wrong key. Nothing is sent anywhere."""

    def __init__(self, key):
        self.key = key

    def list_platform_connections(self):
        time.sleep(0.2)
        if not self.key.startswith("sk_demo"):
            raise RuntimeError("HTTP 401: {'error': 'Invalid API key'}")
        return [{"platformId": "linkedin-elsewhere" if self.key.startswith("sk_demo_elsewhere") else "linkedin-demo"}]


class ScriptedPublora:
    """Publora as the studio's client sees it, kept in memory: a post, and a picture going up with it. A post it was
    given goes out at its time: asked after that, it answers published, with a made-up LinkedIn address."""

    def __init__(self):
        self.media = {}
        self.times = {}       # post group -> its scheduledTime

    def resolve_linkedin_platform_id(self):
        return "linkedin-demo"

    def create_post_once(self, payload, key):
        time.sleep(0.4)
        group = "demo" + key[-6:]
        if payload.get("scheduledTime"):
            self.times[group] = payload["scheduledTime"]
        return {"success": True, "postGroupId": group, "scheduledTime": payload.get("scheduledTime"), "warnings": []}

    def get_upload_url_once(self, post_group_id, file_name, content_type):
        media_id = f"m{len(self.media) + 1}"
        self.media[media_id] = post_group_id
        return {"success": True, "uploadUrl": f"https://upload.demo/{media_id}", "fileUrl": f"https://files.demo/{media_id}",
                "mediaId": media_id}

    def put_upload(self, upload_url, data, content_type):
        time.sleep(0.3)

    def update_post_once(self, post_group_id, body):
        if body.get("scheduledTime"):
            self.times[post_group_id] = body["scheduledTime"]
        return {"success": True, "scheduledTime": body.get("scheduledTime"), "postGroup": {"_id": post_group_id, "status": body.get("status")}}

    def delete_media(self, media_id):
        self.media.pop(media_id, None)
        return {"success": True}

    def delete_post(self, post_group_id):
        return {"success": True}

    def get_post(self, post_group_id):
        media = [{"mediaId": m, "status": "ready"} for m, g in self.media.items() if g == post_group_id]
        at = self.times.get(post_group_id)
        if at and parse_utc(at) <= datetime.now(timezone.utc):
            urn = f"urn:li:share:{post_group_id}"     # made up, as everything here is
            return {"postGroupId": post_group_id, "status": "published", "media": media,
                    "posts": [{"status": "published", "postedId": urn, "permalink": f"https://www.linkedin.com/feed/update/{urn}"}]}
        return {"postGroupId": post_group_id, "status": "scheduled", "posts": [], "media": media}


DEMO_APIFY_KEY = "apify_api_" + "demo" * 9   # made up, shaped like a real one


class DemoApify:
    """The parts of Apify the studio itself asks (app/apify_key.py): /users/me, when Settings › Publishing keeps a key,
    and /users/me/limits, the month under it (made-up figures). It takes DEMO_APIFY_KEY and refuses anything else, as
    Apify refuses a key it does not know. `calls` is each path asked."""

    def __init__(self, key: str = DEMO_APIFY_KEY):
        self.key, self.calls = key, []
        owner = self

        class Answer(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                owner.calls.append(self.path)
                ok = self.path in ("/v2/users/me", "/v2/users/me/limits") and self.headers.get("Authorization") == f"Bearer {owner.key}"
                month = {"current": {"monthlyUsageUsd": 0.42}, "limits": {"maxMonthlyUsageUsd": 5},   # made up, in Apify's shape
                         "monthlyUsageCycle": {"startAt": "2026-11-05T00:00:00.000Z", "endAt": "2026-12-04T23:59:59.999Z"}}
                body = json.dumps({"data": month if self.path.endswith("/limits") else {"id": "demo"}} if ok
                                  else {"error": {"type": "token-not-valid"}}).encode("utf-8")
                self.send_response(200 if ok else 401)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Answer)
        self.api = f"http://127.0.0.1:{self.server.server_address[1]}/v2"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def seed(db: DB) -> None:
    """Demo posts in every state and an interview: the page as it is after a few weeks of use."""
    now = datetime.now(timezone.utc)
    stamp = utcnow()

    def add(status, text, title, **extra):
        cols = {"created_at": stamp, "updated_at": stamp, "title": title, "text": text, "status": status, **extra}
        post_id = db.run(f"INSERT INTO posts ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", tuple(cols.values()))
        versions.record(db, post_id, text, extra.get("first_comment"), "claude", "First draft")
        return post_id

    when = (now + timedelta(days=3)).replace(hour=2, minute=30, second=0, microsecond=0)
    add("published", "Three years ago I wrote my first line of Rust.\n\nToday it runs the billing for 40,000 people.", "Three years of Rust",
        scheduled_at=(now - timedelta(days=4)).isoformat(timespec="seconds"), publora_post_id="demo-published",
        published_url="https://www.linkedin.com/feed/update/urn:li:share:demo-published")      # made up: Open on LinkedIn
    add("scheduled", "Our deploys used to take 22 minutes. Now they take 9.\n\nHere is what we cut, in order.", "Deploy time",
        scheduled_at=when.isoformat(timespec="seconds"), publora_post_id="demo-scheduled")
    add("approved", "The best code review I ever got was one sentence long.\n\n\"Delete this file.\"", "One-sentence review")
    add("draft", POST, "A dated thing you stopped doing", formula="F4 Time-Anchor Confession", notes=dumps(CANNED["draft"]["notes"]))
    conv = db.run("INSERT INTO conversations (mode, session_id, created_at) VALUES ('bank', 'demo-session', ?)", (stamp,))
    db.run("INSERT INTO messages (conversation_id, role, text, created_at) VALUES (?,?,?,?)", (conv, "user", "Let's start.", stamp))
    db.run("INSERT INTO messages (conversation_id, role, text, created_at) VALUES (?,?,?,?)", (conv, "assistant", INTERVIEW[0], stamp))


def sign_in_codex(home: Path) -> None:
    """The stand-in Codex signed in to a made-up ChatGPT account in its home, as `codex login` leaves it."""
    part = lambda value: base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")  # noqa: E731
    claims = {"email": "you@example.com", "https://api.openai.com/auth": {"chatgpt_plan_type": "go"}}
    home.mkdir(parents=True, exist_ok=True)
    (home / "auth.json").write_text(json.dumps({"auth_mode": "chatgpt", "tokens": {
        "id_token": f"{part({'alg': 'none'})}.{part(claims)}.c2ln"}}), encoding="utf-8")


def main() -> None:
    args = sys.argv[1:]
    port = int(args[args.index("--port") + 1]) if "--port" in args else 8791
    folder = Path(args[args.index("--folder") + 1]) if "--folder" in args else Path(tempfile.mkdtemp(prefix="linkedin-studio-demo-"))
    skills = folder / "skills"
    (skills / "references").mkdir(parents=True, exist_ok=True)
    (skills / "skills").mkdir(exist_ok=True)
    link = skills / ".claude" / "skills" / "linkedin-humanizer"
    link.mkdir(parents=True, exist_ok=True)
    (link / "SKILL.md").write_text("demo", encoding="utf-8")
    for template, name in (("bank-template.md", "story-bank.md"), ("voice-template.md", "voice-profile.md")):
        if not (skills / "references" / name).is_file():
            shutil.copy(DEMO / template, skills / "references" / name)
    (skills / ".env").write_text("PUBLORA_API_KEY=sk_demo\nLINKEDIN_PLATFORM_ID=linkedin-demo\n", encoding="utf-8")
    login = folder / "claude-login"
    login.mkdir(exist_ok=True)
    db_path = Path(args[args.index("--db") + 1]) if "--db" in args else folder / "studio.db"
    fresh = not db_path.is_file()
    cfg = Config(skills_dir=skills, claude_bin=Path(sys.executable), claude_config_dir=login, port=port)
    # The stand-in "claude program" is this Python: Settings shows it as Claude Code, as on a PC that has it.
    # What Settings and the setup screen save (the model, the folders) goes to the demo's own config.local.toml, never
    # to the app folder's, which is the real studio's.
    paths.LOCAL = folder / "config.local.toml"
    # The setup screen's "found on this PC": made-up places in the demo's own folder, never this PC's real ones (a claude.exe
    # that is an empty file: nothing runs it, the account it names is DEMO_ACCOUNT)
    (folder / "claude-bin").mkdir(exist_ok=True)
    (folder / "claude-bin" / "claude.exe").touch()
    paths.usual_places = lambda home=None, root=None: {"skills_dir": [skills], "claude_bin": [folder / "claude-bin" / "claude.exe"],
                                                      "claude_config_dir": [login]}
    api_pages.claude_version = paths.claude_version = lambda _cfg: "2.1.292 (Claude Code), the demo's stand-in"
    api_pages.claude_account = paths.claude_account = lambda _cfg, _prefix=None: DEMO_ACCOUNT
    hot.read_all = demo_news                                  # Hot topics: made-up news, never the web
    hot.article = lambda _url, get=None: DEMO_ARTICLE
    # Settings › Publishing's Apify key: asked of a stand-in, kept in a variable of the demo's own and in its process only:
    # the owner's real key is never read, written or sent here.
    apify_key.API = DemoApify().api
    apify_key.VARIABLE, apify_key.REGISTRY = "LINKEDIN_STUDIO_DEMO_APIFY_KEY", False
    db = DB(db_path)
    if fresh and "--empty" not in args and "--db" not in args:
        seed(db)
    publisher = Publisher(db, cfg, client_factory=lambda publora=ScriptedPublora(): publora, key_client=DemoPubloraKey)
    app = create_app(cfg, "demo", db_path=db_path, runner=ScriptedRunner(cfg.story_bank), publisher=publisher,
                     check_publora=True)   # the light check, on the stand-in: a post given a time goes out at it
    publisher.db = app.state.db   # the app's own, as in the real app: Approve, Schedule… and the rest move the page's poll
    # Pictures: a stand-in agy always (never the real one), signed in with --pictures, and then a stand-in Codex too
    tests = ROOT / "tests"
    gemini.HOME = folder / "agy-home"
    (folder / "agy-home" / "brain").mkdir(parents=True, exist_ok=True)
    os.environ.update({"FAKE_AGY_HOME": str(folder / "agy-home"), "FAKE_AGY_LOG": str(folder / "agy-calls.jsonl"),
                       "FAKE_CODEX_LOG": str(folder / "codex-calls.jsonl")})
    pictures = "--pictures" in args
    if pictures:
        (folder / "agy-home" / "signed-in").write_text("yes", encoding="utf-8")
        sign_in_codex(folder / "codex-home")
    codex.configure(dataclasses.replace(cfg, codex_home=str(folder / "codex-home") if pictures else ""), db_path.parent,
                    prefix=[sys.executable, str(tests / "fake_codex.py")] if pictures else None,
                    agy=[sys.executable, str(tests / "fake_agy.py")])
    print(json.dumps({"url": f"http://127.0.0.1:{port}/auth?token=demo", "folder": str(folder), "started": db.started}), flush=True)
    uvicorn.run(app, host="127.0.0.1", port=port, log_config=None, access_log=False)


if __name__ == "__main__":
    main()
