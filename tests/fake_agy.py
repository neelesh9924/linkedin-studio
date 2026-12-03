"""Stands in for agy (Google's Antigravity CLI) in tests: the same file in Website Studio and LinkedIn Studio. It keeps
its conversations in FAKE_AGY_HOME (a test's own folder; without one it refuses to run), as agy keeps them in
~/.gemini/antigravity-cli, and never anywhere else.

usage --json   the plan's allowance, as agy prints it, while FAKE_AGY_HOME/signed-in is there (FAKE_AGY_LEFT: the
               five-hour and weekly fractions left, "0.98,0.995" unless set); otherwise it says it is not signed in
-p <prompt> …  draws as agy does: a JPG in <home>/brain/<conversation id>/ (with a copy under .system_generated, which
               is not the picture, and a subagent's folder of its own beside it), then one JSON line. FAKE_AGY_MODE: ok
               (default), three (three versions, the newest last), busy (Google's 503, no picture), busy-once (busy the
               first time only), spent (the allowance used up: 429), signed-out, none (says done, draws nothing), hang
               (waits for ever), late (draws, then waits for ever). FAKE_AGY_DELAY: seconds before it answers.
               FAKE_AGY_PICTURE: a picture file to draw instead of the built-in one.
(nothing)      the sign-in's window: FAKE_AGY_LOGIN ok (default) signs in after FAKE_AGY_LOGIN_DELAY seconds, hang waits
               for ever, fail closes with no sign-in
Each call is one JSON line in FAKE_AGY_LOG, when it is set: its arguments, its working folder and what was in it, and
which keys and credentials its environment held (it should hold none).
"""
import base64
import json
import os
import sys
import time
import uuid
from pathlib import Path

argv = sys.argv[1:]
if not os.environ.get("FAKE_AGY_HOME"):
    sys.stdout.write("fake agy: FAKE_AGY_HOME is not set, so it does nothing\n")
    sys.exit(3)
home = Path(os.environ["FAKE_AGY_HOME"])
SECRETS = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_CLOUD_PROJECT", "AGY_ACCOUNT",
           "AGY_ADC_AUTH", "OPENAI_API_KEY", "GITHUB_TOKEN", "STUDIO_TEST_SECRET")
# A piece of art as Gemini draws one: 96 x 96, a flat green ground, a brown disc in a white border, a hole in the middle.
JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAUDBAQEAwUEBAQFBQUGBwwIBwcHBw8LCwkMEQ8SEhEPERETFhwXExQaFRERGCEYGh0dHx8fExciJCIe"
    "JBweHx7/2wBDAQUFBQcGBw4ICA4eFBEUHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh7/wAARCABgAGAD"
    "ASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKB"
    "kaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZ"
    "mqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQF"
    "BgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5"
    "OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX"
    "2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDQooor8SP5vCiiigAooooAKKKKACiiigAooooAKKKKACiit3wV4X1DxVqws7MeXCmG"
    "uLhhlYV9fcnnC9/YAkaUaM601Tpq7ZtQoVMRUVKkryeyMKum0/wD4wvoTNBoVyihtpE5WFs4B+65BI564xXuvgvwlpXhewSG0iSW7KkTXbIPMkJx"
    "kZ7LwMKDjgdTkmh4k+JvgPw9c/ZdU8TWST73jeKDdcPGyEBlcRhihBOMNjofQ19lheFIKCliqlvJW0+bv+R+i5dwB7SKeKm7vpHp89b/AHHjl78P"
    "fGVpbPcS6HMyJjIikSVuTjhUYsevYVzM8UsEzwTxvFLGxR0dSGVgcEEHoRX0Do/xb+HOq3LW9r4rso3VC5N0r2yYyBw0qqpPPQHPX0NdH4l8P6V4"
    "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"
    "BRRRQAUUUUAFFFFABRRRQB//2Q==")
CAPACITY = "UNAVAILABLE (code 503): No capacity available for model gemini-3.1-flash-image on the server"


def say(reply):
    sys.stdout.write(json.dumps({"conversation_id": "", "status": "SUCCESS", "response": "", "duration_seconds": 1.5,
                                 "num_turns": 1, "usage": {"input_tokens": 1, "output_tokens": 1}, **reply}) + "\n")
    sys.stdout.flush()


def record():
    if os.environ.get("FAKE_AGY_LOG"):
        here = Path.cwd()
        with open(os.environ["FAKE_AGY_LOG"], "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"argv": argv, "cwd": str(here), "cwd_held": sorted(p.name for p in here.iterdir()),
                                 "secrets": [name for name in SECRETS if name in os.environ]}) + "\n")


def drawn(folder, name, data):
    folder.mkdir(parents=True, exist_ok=True)
    stamp = int(time.time() * 1000)
    (folder / f"{name}_{stamp}.jpg").write_bytes(data)
    time.sleep(0.05)   # each its own time, as agy's are


def tries():
    count = home / "tries"
    done = int(count.read_text()) if count.is_file() else 0
    count.write_text(str(done + 1))
    return done


record()
if argv[:1] == ["usage"]:
    if not (home / "signed-in").is_file():
        say({"status": "ERROR", "response": "You are not signed in. Run agy and sign in with your Google account."})
        sys.exit(1)
    hours, weekly = (float(x) for x in (os.environ.get("FAKE_AGY_LEFT") or "0.98,0.995").split(","))
    buckets = [{"id": "gemini-weekly", "name": "Weekly Limit Remaining", "window": "weekly", "remaining_fraction": weekly,
                "reset_time": "2026-12-10T09:44:23Z"},
               {"id": "gemini-5h", "name": "Five Hour Limit Remaining", "window": "5h", "remaining_fraction": hours,
                "reset_time": "2026-12-03T14:44:23Z"}]
    say({"response": "".join(f"Gemini Models\t{b['name']}\t{round(b['remaining_fraction'] * 100)}%\t{b['reset_time']}\n"
                             for b in buckets), "duration_seconds": 0, "num_turns": 0,
         "command": {"name": "usage", "data": {"description": "Within each group, models share a weekly limit and a "
                                                              "5-hour limit.",
                                               "groups": [{"name": "Gemini Models", "buckets": buckets}]}}})
    sys.exit(0)

if argv[:1] == ["-p"]:
    mode = os.environ.get("FAKE_AGY_MODE", "ok")
    time.sleep(float(os.environ.get("FAKE_AGY_DELAY") or 0))
    if mode == "hang":
        time.sleep(120)
    if mode == "signed-out" or not (home / "signed-in").is_file():
        sys.stderr.write("Error: you are not signed in. Run agy and sign in with your Google account.\n")
        sys.exit(1)
    if mode == "busy-once":
        mode = "busy" if tries() == 0 else "ok"
    conversation, helper = str(uuid.uuid4()), str(uuid.uuid4())
    folder = home / "brain" / conversation
    # its log, as agy writes it: the request first; then, as it hands the drawing to its helper, the folder it works in
    (folder / ".system_generated" / "logs").mkdir(parents=True, exist_ok=True)
    (folder / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"step_index": 0, "type": "USER_INPUT", "content": argv[1][:200]}) + "\n"
        + json.dumps({"step_index": 2, "type": "GENERIC", "content": json.dumps(
            {"conversationId": helper, "workspaceUris": [Path.cwd().as_uri()]})}) + "\n", encoding="utf-8")
    (folder / ".system_generated" / "subagents").mkdir(parents=True, exist_ok=True)
    (folder / ".system_generated" / "subagents" / f"{helper}.json").write_text("{}", encoding="utf-8")
    (home / "brain" / helper / ".system_generated" / "logs").mkdir(parents=True, exist_ok=True)
    (home / "brain" / helper / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"step_index": 0, "type": "SYSTEM_MESSAGE", "content": "Draw the image the brief asks for."}) + "\n",
        encoding="utf-8")
    picture = Path(os.environ["FAKE_AGY_PICTURE"]).read_bytes() if os.environ.get("FAKE_AGY_PICTURE") else JPEG
    if mode in ("ok", "three", "late"):
        for n in range(3 if mode == "three" else 1):
            drawn(folder, "picture" if n == 0 else f"picture_v{n + 1}", picture + f"v{n + 1}".encode())
        (folder / ".system_generated" / "logs" / "media").mkdir(parents=True, exist_ok=True)
        (folder / ".system_generated" / "logs" / "media" / "step_6_media_0.jpg").write_bytes(picture + b"copy")
    if mode == "late":
        time.sleep(120)
    response = {"busy": f"Unable to generate the image: the image-generator subagent reported {CAPACITY}.",
                "spent": "Unable to generate the image: RESOURCE_EXHAUSTED (code 429): Quota exceeded for this account."
                }.get(mode, "done")
    say({"conversation_id": conversation, "response": response + "\n"})
    sys.exit(0)

if not argv:
    login = os.environ.get("FAKE_AGY_LOGIN", "ok")
    if login == "hang":
        time.sleep(120)
    time.sleep(float(os.environ.get("FAKE_AGY_LOGIN_DELAY") or 0.3))
    if login == "fail":
        sys.exit(1)
    home.mkdir(parents=True, exist_ok=True)
    (home / "signed-in").write_text("yes", encoding="utf-8")
    sys.exit(0)

sys.stdout.write(f"fake agy: unknown command {argv}\n")
sys.exit(2)
