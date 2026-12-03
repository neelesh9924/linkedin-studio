import dataclasses
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import apify_key, gemini, hot  # noqa: E402
from app.claude_runner import ClaudeRunner  # noqa: E402
from app.config import Config  # noqa: E402
from app.db import dumps, utcnow  # noqa: E402

FAKE = Path(__file__).with_name("fake_claude.py")


@pytest.fixture(autouse=True)
def no_news_from_the_web(monkeypatch):
    """Hot topics never reaches the network in a test: a read gets this refusal (a test gives its own `get`)."""
    def refuse(url, limit):
        raise hot.Refused("Tests never reach the network.")
    monkeypatch.setattr(hot, "http_get", refuse)


@pytest.fixture(autouse=True)
def no_real_apify_key(monkeypatch):
    """The Apify key in a test is a variable of the test's own, in this process only (never the Windows user variable),
    and is asked of nothing real: a test that sets one points apify_key.API at a stand-in."""
    monkeypatch.setattr(apify_key, "REGISTRY", False)
    monkeypatch.setattr(apify_key, "VARIABLE", "LINKEDIN_STUDIO_TEST_APIFY_KEY")
    monkeypatch.setattr(apify_key, "API", "http://127.0.0.1:9/v2")   # nothing listens there
    monkeypatch.setenv("LINKEDIN_STUDIO_TEST_APIFY_KEY", "")   # none; and whatever a test sets goes when it ends


@pytest.fixture(autouse=True)
def no_real_agy(tmp_path, monkeypatch):
    """Gemini's pictures in a test: agy's home is a folder of the test's own (the stand-in, tests/fake_agy.py, draws
    there), never ~/.gemini; the sign-in's window stays hidden; a busy model is tried again at once. The cfg fixture
    names an agy that is nowhere, so nothing finds the real one: a test that draws with Gemini gives the stand-in."""
    monkeypatch.setattr(gemini, "HOME", tmp_path / "agy-home")
    monkeypatch.setattr(gemini, "WAIT", 0.2)
    monkeypatch.setattr(gemini, "SHOW", gemini.NO_WINDOW)
    monkeypatch.setenv("FAKE_AGY_HOME", str(tmp_path / "agy-home"))
    monkeypatch.setenv("FAKE_AGY_LOG", str(tmp_path / "agy.jsonl"))
    for name in ("FAKE_AGY_MODE", "FAKE_AGY_LOGIN", "FAKE_AGY_LEFT", "FAKE_AGY_PICTURE", "FAKE_AGY_DELAY"):
        monkeypatch.delenv(name, raising=False)


REAL_SKILLS = ROOT.parent / "linkedin-skills"    # the real clone, next to this folder; tests that need it skip without it
TOKEN = "t0ken-for-tests"


def make_skills(folder: Path) -> Path:
    """The parts of a linkedin-skills clone the app looks for before it will start."""
    (folder / "references").mkdir(parents=True)
    (folder / "skills").mkdir()
    link = folder / ".claude" / "skills" / "linkedin-humanizer"
    link.mkdir(parents=True)
    (link / "SKILL.md").write_text("test", encoding="utf-8")
    return folder


@pytest.fixture
def cfg(tmp_path) -> Config:
    skills = make_skills(tmp_path / "skills")
    (skills / ".env").write_text("PUBLORA_API_KEY=sk_test_secret\nAPIFY_TOKEN=apify_api_your_token_here\n",
                                 encoding="utf-8")
    confdir = tmp_path / "claude-config"
    confdir.mkdir()
    return Config(skills_dir=skills, claude_bin=Path(sys.executable), claude_config_dir=confdir, port=8799,
                  monthly_post_limit=15, timezone="Asia/Kolkata", model="sonnet", max_turns=12, timeout_seconds=30,
                  gemini_bin=str(tmp_path / "no-agy" / "agy.exe"))


@pytest.fixture
def fake_runner(cfg):
    return ClaudeRunner(cfg, prefix=[sys.executable, str(FAKE)])


def with_(cfg: Config, **kw) -> Config:
    return dataclasses.replace(cfg, **kw)


def add_post(db, status="draft", text="A finished post.", **extra) -> int:
    now = utcnow()
    cols = {"created_at": now, "updated_at": now, "title": "A post", "text": text, "status": status, **extra}
    return db.run(f"INSERT INTO posts ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", tuple(cols.values()))


def add_job(db, kind, status="done", params=None, result=None, **extra) -> int:
    cols = {"kind": kind, "status": status, "params": dumps(params or {}), "created_at": utcnow(),
            "result": dumps(result) if result is not None else None, **extra}
    return db.run(f"INSERT INTO jobs ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", tuple(cols.values()))
