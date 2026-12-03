"""ChatGPT and Gemini side by side in LinkedIn Studio (the owner's word, 3 Dec 2026): a post's chat asked for a picture has
both draw at once and waits for the owner's pick, shown with the run (/api/state's job, /api/pick/{id}/{by}, /api/pick),
ChatGPT's when no pick comes in time, the other alone when one can't; both counted; the picture kept with who drew it; a
card's art drawn piece by piece at once, each picked, Gemini's cut from the flat ground it drew it on; Settings › Gemini;
make_image offered when only Gemini can draw. Through the stand-ins (tests/fake_codex.py, tests/fake_agy.py): no test
runs the real Codex or agy, or reads ~/.gemini."""
import base64
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

import pytest
from conftest import ROOT, TOKEN, add_post, with_
from fastapi.testclient import TestClient
from test_chat import CARD, StandIn, ask, stand_in_render, tool

from app import carousel, codex, gemini
from app.claude_runner import RunResult
from app.db import loads
from app.jobs import wait_for
from app.main import create_app

FAKE_CODEX = [sys.executable, str(Path(__file__).with_name("fake_codex.py"))]
FAKE_AGY = [sys.executable, str(Path(__file__).with_name("fake_agy.py"))]
PROMPT = "A calm desk at night, a closed laptop and a cup of tea, in soft flat shapes"


def _browser():
    from launch import find_browser
    return find_browser("")


BROWSER = _browser()
needs_browser = pytest.mark.skipif(not BROWSER, reason="needs Chrome or Edge to fit the pictures")


def sign_in_codex(home):
    """The stand-in Codex signed in to ChatGPT in this home, as `codex login` leaves it."""
    part = lambda value: base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")  # noqa: E731
    claims = {"email": "owner@example.com", "https://api.openai.com/auth": {"chatgpt_plan_type": "go"}}
    home.mkdir(parents=True, exist_ok=True)
    (home / "auth.json").write_text(json.dumps({"auth_mode": "chatgpt", "tokens": {
        "id_token": f"{part({'alg': 'none'})}.{part(claims)}.c2ln"}}), encoding="utf-8")


def png_size(data):
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", data[16:24])


def pixels(png, points):
    """The RGBA of a PNG at these points (fractions of its size), as the browser reads it."""
    folder = Path(tempfile.mkdtemp(prefix="linkedin-studio-test-pixels-"))
    try:
        page = folder / "read.html"
        page.write_text(f"""<!doctype html><body><img id="i" src="data:image/png;base64,{base64.b64encode(png).decode()}">
<pre id="out"></pre><script>addEventListener("load", function () {{
  var img = document.getElementById("i"), c = document.createElement("canvas"); c.width = img.naturalWidth; c.height = img.naturalHeight;
  var g = c.getContext("2d"); g.drawImage(img, 0, 0);
  document.getElementById("out").textContent = JSON.stringify({json.dumps(points)}.map(function (p) {{
    return Array.from(g.getImageData(Math.round(p[0] * (c.width - 1)), Math.round(p[1] * (c.height - 1)), 1, 1).data); }}));
}});</script>""", encoding="utf-8")
        done = subprocess.run([BROWSER, "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions",
                               f"--user-data-dir={folder / 'profile'}", "--dump-dom", "--virtual-time-budget=5000", page.as_uri()],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return json.loads(re.search(r'<pre id="out">(.*?)</pre>', done.stdout, re.S).group(1))


@pytest.fixture
def both(cfg, tmp_path, monkeypatch):
    """A studio whose ChatGPT (the stand-in Codex) and Gemini (the stand-in agy) are both signed in."""
    monkeypatch.setattr(carousel, "available", lambda: False)
    sign_in_codex(tmp_path / "codex-home")
    (tmp_path / "agy-home").mkdir(exist_ok=True)
    (tmp_path / "agy-home" / "signed-in").write_text("yes", encoding="utf-8")
    monkeypatch.setenv("FAKE_CODEX_LOG", str(tmp_path / "codex.jsonl"))
    runner = StandIn()
    chosen = with_(cfg, codex_home=str(tmp_path / "codex-home"))
    app = create_app(chosen, TOKEN, db_path=tmp_path / "pictures.db", runner=runner)
    codex.configure(chosen, tmp_path, prefix=FAKE_CODEX, agy=FAKE_AGY)   # the stand-ins, counted beside the database
    with TestClient(app, base_url=f"http://127.0.0.1:{cfg.port}", headers={"Origin": cfg.origin}) as client:
        client.cookies.set("studio_session", TOKEN)
        yield client, app, runner
    codex.chatgpt_stop_sign_in()
    codex.gemini_stop_sign_in()


def picks_of(client, job, many=1, timeout=60):
    """The picks the job shows the owner, once `many` are there."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        jobs = {j["id"]: j for j in client.get("/api/state").json()["jobs"]}
        if len((jobs.get(job) or {}).get("picks") or []) >= many:
            return jobs[job]["picks"]
        time.sleep(0.1)
    raise AssertionError("no pick was shown")


def agy_calls(tmp_path):
    log = tmp_path / "agy.jsonl"
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.is_file() else []


@needs_browser
def test_both_draw_and_the_owner_picks_in_the_chat(both, cfg, tmp_path):
    client, app, runner = both
    db = app.state.db
    post = add_post(db)
    out = {}
    runner.script = lambda req: (out.update(answer=tool(client, req, "make_image", {"prompt": PROMPT})),
                                 RunResult(outcome="ok", text="Made one.", clean_text="Made one."))[1]
    job = ask(client, post, "An illustration please")
    pick = picks_of(client, job)[0]
    assert (pick["choices"], pick["kind"], pick["names"]["gemini"]) == (["chatgpt", "gemini"], "picture", "Gemini")
    assert pick["words"] == PROMPT and gemini.PICK_WAIT - 30 < pick["left"] <= gemini.PICK_WAIT
    served = {}
    for by in ("chatgpt", "gemini"):
        r = client.get(f"/api/pick/{pick['id']}/{by}")
        assert r.status_code == 200 and png_size(r.content) == (1200, 627), "each fitted to LinkedIn's size"
        assert r.headers["cache-control"] == "no-store" and "sandbox" in r.headers["content-security-policy"]
        served[by] = r.content
    assert served["chatgpt"] != served["gemini"]
    assert client.get(f"/api/pick/{pick['id']}/claude").status_code == 404
    assert client.post("/api/pick", json={"id": pick["id"], "by": "gemini"}).json() == {"ok": True}
    wait_for(db, job, 30)
    said, failed = out["answer"]
    assert not failed and "drawn by Gemini" in said and "The owner picked Gemini's over ChatGPT's." in said
    shown = client.get(f"/api/post/{post}").json()
    assert [p["source"] for p in shown["pictures"]] == ["gemini"]
    assert client.get(shown["pictures"][0]["url"]).content == served["gemini"], "the one picked, kept with the post"
    assert (codex.made_today(cfg, tmp_path), codex.made_today(cfg, tmp_path, "gemini")) == (1, 1), \
        "both spent an allowance: both are counted, the one set aside too"
    assert client.post("/api/pick", json={"id": pick["id"], "by": "chatgpt"}).status_code == 409
    drawing = [c for c in agy_calls(tmp_path) if c["argv"][:1] == ["-p"]][0]
    assert "Aspect ratio: 16:9." in drawing["argv"][1] and PROMPT in drawing["argv"][1]
    assert "made for one LinkedIn post" in drawing["argv"][1], "the studio's own rules, as ChatGPT gets them"
    assert drawing["secrets"] == []


@needs_browser
def test_no_pick_in_time_uses_chatgpt_s(both, cfg, tmp_path, monkeypatch):
    client, app, runner = both
    monkeypatch.setattr(gemini, "PICK_WAIT", 2)
    db = app.state.db
    post = add_post(db)
    out = {}
    runner.script = lambda req: (out.update(answer=tool(client, req, "make_image", {"prompt": PROMPT})),
                                 RunResult(outcome="ok", text="Made one.", clean_text="Made one."))[1]
    wait_for(db, ask(client, post, "An illustration please"), 60)
    said, failed = out["answer"]
    assert not failed and "drawn by ChatGPT" in said and "No pick came within 2 seconds" in said
    assert [p["source"] for p in client.get(f"/api/post/{post}").json()["pictures"]] == ["chatgpt"]
    assert codex.made_today(cfg, tmp_path, "gemini") == 1


@needs_browser
def test_gemini_draws_alone_when_chatgpt_can_t(both, cfg, tmp_path):
    client, app, runner = both
    (tmp_path / "codex-home" / "auth.json").unlink()
    db = app.state.db
    post = add_post(db)
    out = {}
    runner.script = lambda req: (out.update(answer=tool(client, req, "make_image", {"prompt": PROMPT, "shape": "square"})),
                                 RunResult(outcome="ok", text="Made one.", clean_text="Made one."))[1]
    wait_for(db, ask(client, post, "An illustration please"), 60)
    said, failed = out["answer"]
    assert not failed and "drawn by Gemini" in said and "ChatGPT drew none (Codex is not signed in to ChatGPT" in said
    picture = client.get(f"/api/post/{post}").json()["pictures"][0]
    assert (picture["source"], picture["width"], picture["height"]) == ("gemini", 1080, 1080)
    assert not (tmp_path / "codex.jsonl").is_file(), "Codex is not run when it can't draw"


@needs_browser
def test_a_card_s_art_is_drawn_at_once_each_piece_picked_and_gemini_s_cut_from_its_ground(both, tmp_path, monkeypatch):
    client, app, runner = both
    monkeypatch.setattr(carousel, "available", lambda: True)
    monkeypatch.setattr(carousel, "render", stand_in_render)
    db = app.state.db
    post = add_post(db)
    out = {}
    runner.script = lambda req: (out.update(answer=tool(client, req, "make_carousel", CARD)),
                                 RunResult(outcome="ok", text="Made it.", clean_text="Made it."))[-1]
    job = ask(client, post, "Make a card.")
    shown = picks_of(client, job, many=2)
    assert [p["kind"] for p in shown] == ["art", "art"], "both pieces drawn at once, both shown to pick"
    for pick in shown:
        assert png_size(client.get(f"/api/pick/{pick['id']}/gemini").content) == (1080, 1080)
        assert client.post("/api/pick", json={"id": pick["id"], "by": "gemini"}).json() == {"ok": True}
    wait_for(db, job, 60)
    said, failed = out["answer"]
    assert not failed and "2 pieces drawn by Gemini" in said
    drawings = [c["argv"][1] for c in agy_calls(tmp_path) if c["argv"][:1] == ["-p"]]
    assert len(drawings) == 2 and all("transparent" not in d and "perfectly flat, solid, uniform" in d for d in drawings), \
        "Gemini is asked for a flat ground, which a JPG can have"
    files = carousel.art_files(loads(db.one("SELECT spec FROM images WHERE source='card'")["spec"], {}))
    art = (tmp_path / "images" / files[0]).read_bytes()
    corner, middle = pixels(art, [[0.02, 0.02], [0.5, 0.36]])
    assert corner[3] == 0, "its flat ground made clear: the slide's own ground shows round it"
    assert middle[3] == 255, "the drawing itself stays whole"


def test_settings_gemini_card(both, tmp_path):
    client, app, _runner = both
    first = client.get("/api/gemini").json()
    assert first["found"] and first["path"].endswith("fake_agy.py"), "the stand-in, by its path"
    card = client.post("/api/gemini/check", json={}).json()
    assert (card["ok"], card["signedIn"], card["today"], card["per_request"], card["checking"]) == (True, True, 0, 4, False)
    assert [(lim["window"], lim["left"]) for lim in card["limits"]] == [("weekly", 0.995), ("5h", 0.98)]
    assert re.fullmatch(r"Thu 10 Dec, \d{1,2}:\d\d [ap]m", card["limits"][0]["renews"])
    assert all(c["secrets"] == [] for c in agy_calls(tmp_path))
    (tmp_path / "agy-home" / "signed-in").unlink()
    card = client.post("/api/gemini/check", json={}).json()
    assert not card["ok"] and not card["signedIn"] and "Sign in" in card["error"]
    assert client.post("/api/gemini/login", json={}).json() == {"ok": True}
    end = time.monotonic() + 20
    while client.get("/api/gemini").json()["login"]["state"] != "done" and time.monotonic() < end:
        time.sleep(0.1)
    assert client.post("/api/gemini/check", json={}).json()["signedIn"] is True
    assert [c["argv"] for c in agy_calls(tmp_path) if c["argv"][:1] != ["usage"]] == [[]], "the sign-in's window: agy itself"


def test_agy_s_path_is_found_by_itself_or_given_whole(cfg, tmp_path):
    example = tmp_path / "config.example.toml"
    shutil.copy(ROOT / "config.example.toml", example)
    local = tmp_path / "config.local.toml"
    codex.configure(with_(cfg, codex_home=""), tmp_path / "data", prefix=FAKE_CODEX, local=local, example=example)
    with pytest.raises(codex.CodexError, match="There is no agy at that path"):
        codex.set_gemini_bin(str(tmp_path / "nowhere" / "agy.exe"))
    given = tmp_path / "tools" / "agy.exe"
    given.parent.mkdir()
    given.write_bytes(b"MZ")
    codex.set_gemini_bin(f'"{given}"')
    assert tomllib.loads(local.read_text(encoding="utf-8"))["gemini_bin"] == str(given)
    card = codex.gemini_status()
    assert (card["named"], card["path"], card["found"]) == (str(given), str(given), True)
    codex.set_gemini_bin("")
    assert tomllib.loads(local.read_text(encoding="utf-8"))["gemini_bin"] == "", "emptied: the studio's to find again"


@needs_browser
def test_make_image_is_offered_when_only_gemini_can_draw(both, tmp_path):
    client, app, runner = both
    (tmp_path / "codex-home" / "auth.json").unlink()
    db = app.state.db
    codex._gemini().usage()   # as Settings' reading left it: signed in
    wait_for(db, ask(client, add_post(db), "Make an illustration"), 10)
    assert "mcp__studio__make_image" in runner.requests[-1].policy.allow
    (tmp_path / "agy-home" / "signed-in").unlink()
    codex._gemini().usage()   # signed out now
    wait_for(db, ask(client, add_post(db), "Make an illustration"), 10)
    assert "mcp__studio__make_image" not in runner.requests[-1].policy.allow, "neither can draw: no picture offered"
