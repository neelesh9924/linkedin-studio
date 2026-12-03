"""ChatGPT's pictures, through OpenAI's Codex CLI signed in as the owner's ChatGPT account.

Ported from the owner's other studio (its app/codex.py), the way that was tried and found to work:

    codex exec --skip-git-repo-check --ephemeral -C <an empty folder> "<prompt> … exactly once …"

with nothing on stdin (it would wait for more, or add it to the prompt), then the picture is taken
from <CODEX_HOME>/generated_images/<the run's session id>/. Asked to save the file itself, Codex
runs read-only there, tries again, and makes three pictures for one: so it is told not to.

The CLI is run as codex.exe itself, never through npm's codex.cmd, so a prompt is never read by cmd.exe.

The sign-in is the CODEX_HOME that config.local.toml names as codex_home. It has no default: a PC's
own ~/.codex may be signed in to another account, so with no codex_home pictures are off and Codex
never runs. Who is signed in is read from that home's auth.json (the id_token's email and plan, nothing
else; no token is ever shown, logged or kept). "Sign in" runs `codex login` with that CODEX_HOME. Every
picture spends the owner's ChatGPT allowance, so each is counted (data/chatgpt.json).

What the studio calls (after configure(cfg), which create_app does with the app's own settings):
chatgpt_ready, chatgpt_status, chatgpt_sign_in, chatgpt_stop_sign_in, set_codex_home and make_picture,
which adds the studio's rules to the prompt and fits the picture to LinkedIn's size as a PNG, the way
That studio fits one: drawn on a canvas in the PC's Chrome or Edge, headless, in a profile of its own.

Gemini draws beside ChatGPT (gemini.py, the shared module: the owner's word of 3 Dec 2026). make_picture draws each
picture as gemini.side_by_side says: when both can, ChatGPT and Gemini draw at once and the owner picks one in the
post's chat (ChatGPT's when no pick comes within gemini.PICK_WAIT); when one can't, the other draws alone. Both are
counted (data/chatgpt.json: Gemini's beside ChatGPT's). gemini_ready, gemini_status, gemini_sign_in,
gemini_stop_sign_in and set_gemini_bin are Settings › Gemini's; pictures_ready says whether either can draw.
"""
from __future__ import annotations

import base64
import dataclasses
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

from . import gemini, paths
from .claude_runner import CREATE_NO_WINDOW, kill_tree
from .config import DATA_DIR, Config
from .winjob import Job

# Left out of Codex's environment: anything that would sign it in as someone other than the
# ChatGPT account in its CODEX_HOME.
BLOCKED = {"OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL", "CODEX_HOME", "CODEX_ACCESS_TOKEN"}
ONCE = ("Use your image generation tool exactly once to make this picture. Do not save, copy or move the image "
        "anywhere and do not run any commands; do not generate a second image. When it is generated, reply with "
        "the single word done.")
MAKE_TIMEOUT = 300
LOGIN_TIMEOUT = 600
PICTURES = (".png", ".jpg", ".jpeg", ".webp")
_SESSION = re.compile(r"session id:\s*([0-9A-Za-z-]{8,64})")
NO_HOME = ("ChatGPT's pictures are off: no Codex home is set. Name the folder Codex keeps your ChatGPT sign-in in "
           "(Settings › ChatGPT, or codex_home in config.local.toml, for example C:\\Users\\you\\.codex-personal), "
           "then press Sign in. The PC's own .codex folder is never used.")
NOT_SET_UP = "ChatGPT's pictures are not set up in this build yet."
SHAPES = {"landscape": (1200, 627), "square": (1080, 1080)}   # LinkedIn's sizes for a post's picture
ASPECTS = {"landscape": "16:9", "square": "1:1"}               # what Gemini is asked for, the nearest it draws
COUNTED = {"chatgpt": "made", "gemini": "gemini"}              # where each one's pictures are counted in chatgpt.json
CARD_FRESH = 300   # seconds Settings › Gemini's reading stays fresh: `agy usage` takes several seconds, so it is read apart
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_lock = threading.Lock()


class CodexError(RuntimeError):
    """A picture that could not be made, in the owner's words. `made`: how many ChatGPT made all the same (one made just
    before a Stop or the time limit spent the owner's allowance, and is counted)."""

    def __init__(self, message: str, made: int = 0):
        super().__init__(message)
        self.made = made


# ---- where things are ----

def home_of(cfg: Config) -> Path | None:
    """The Codex home config.local.toml names (its sign-in, its generated_images), or None: there is no default."""
    text = (cfg.codex_home or "").strip()
    return Path(text) if text else None


def home_problem(cfg: Config) -> str:
    """Why the Codex home cannot be used, in plain words ("" when it can)."""
    home = home_of(cfg)
    if home is None:
        return NO_HOME
    if not home.is_absolute():
        return f"ChatGPT's pictures are off: codex_home in config.local.toml is not a full path ({home})."
    return ""


def codex_found(cfg: Config) -> str:
    """The Codex CLI as config.local.toml names it, or as PATH has it ("" for none)."""
    return (cfg.codex_bin or "").strip() or shutil.which("codex") or ""


def codex_exe(found: str) -> str | None:
    """The Codex CLI's own program for the one found, or None. npm puts a codex.cmd on PATH, which runs
    codex.exe through Node; the studio runs codex.exe itself, so that a prompt is never read by cmd.exe."""
    path = Path(found) if found else None
    if path is None or not path.is_file():
        return None
    if path.suffix.lower() == ".exe":
        return str(path)
    package = path.parent / "node_modules" / "@openai" / "codex"
    for vendor in (package / "node_modules" / "@openai" / "codex-win32-x64" / "vendor", package / "vendor"):
        exe = vendor / "x86_64-pc-windows-msvc" / "bin" / "codex.exe"
        if exe.is_file():
            return str(exe)
    return None


# ---- who is signed in ----

def _claims(token: str) -> dict:
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def who(home: Path | None) -> dict | None:
    """Who is signed in to Codex in this home: {email, plan}, or None. Reads only the id_token's
    email and plan: no token leaves this function."""
    if home is None:
        return None
    try:
        raw = json.loads((Path(home) / "auth.json").read_text(encoding="utf-8"))
        claims = _claims(raw["tokens"]["id_token"])
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
        return None
    if not isinstance(claims, dict):
        return None
    auth = claims.get("https://api.openai.com/auth") if isinstance(claims.get("https://api.openai.com/auth"), dict) else {}
    email = claims.get("email") if isinstance(claims.get("email"), str) else ""
    plan = auth.get("chatgpt_plan_type") if isinstance(auth.get("chatgpt_plan_type"), str) else ""
    return {"email": email[:120], "plan": plan[:40]} if email or plan else None


# ---- the count: every picture spends the owner's allowance ----

def counter_file(data_dir: Path = DATA_DIR) -> Path:
    return Path(data_dir) / "chatgpt.json"


def _counted(data_dir: Path) -> dict:
    """chatgpt.json as it is: each one's list of pictures made ({} when there is none yet)."""
    try:
        raw = json.loads(counter_file(data_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {key: raw[key] for key in COUNTED.values() if isinstance(raw, dict) and isinstance(raw.get(key), list)}


def made_today(cfg: Config, data_dir: Path = DATA_DIR, by: str = "chatgpt") -> int:
    """How many pictures ChatGPT (or Gemini, `by`) made for the studio today (in the app's time zone)."""
    today = datetime.now(cfg.tz).date().isoformat()
    return sum(int(e.get("count") or 0) for e in _counted(data_dir).get(COUNTED[by], [])
               if isinstance(e, dict) and str(e.get("at", "")).startswith(today))


def count(cfg: Config, pictures: int, data_dir: Path = DATA_DIR, by: str = "chatgpt") -> None:
    """Count pictures ChatGPT (or Gemini, `by`) made: every one spends the owner's allowance, even one not used (the
    one not picked of two, too)."""
    with _lock:
        kept = _counted(data_dir)
        kept[COUNTED[by]] = kept.get(COUNTED[by], []) + [{"at": datetime.now(cfg.tz).isoformat(timespec="seconds"),
                                                          "count": pictures}]
        path = counter_file(data_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".tmp")
        temp.write_text(json.dumps({key: value[-1000:] for key, value in kept.items()}), encoding="utf-8")
        os.replace(temp, path)


class Codex:
    """Runs the Codex CLI: its version, its sign-in, one picture. Tests give a stand-in as the prefix."""

    def __init__(self, cfg: Config, data_dir: Path = DATA_DIR, prefix: list[str] | None = None):
        self.cfg = cfg
        self.data_dir = Path(data_dir)
        self.prefix = prefix
        self._lock = threading.Lock()
        self.login = {"state": "idle", "error": ""}   # idle | waiting | done | failed
        self._login_cancel = threading.Event()

    def base_command(self) -> tuple[list[str] | None, str]:
        """(the program as a list, or None; where it was found, as the owner reads it)."""
        if self.prefix:
            return list(self.prefix), "a stand-in"
        found = codex_found(self.cfg)
        exe = codex_exe(found)
        return ([exe] if exe else None), found

    def env(self, home: Path) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k.upper() not in BLOCKED}
        env["CODEX_HOME"] = str(home)
        return env

    def _run(self, cmd: list[str], home: Path, timeout: float, cancel: threading.Event | None = None,
             cwd: str | None = None) -> tuple[str, int | None, str]:
        """(outcome, exit code, output): outcome is ok, timeout or cancelled. Its whole tree dies on a stop."""
        cancel = cancel or threading.Event()
        lines: list[str] = []
        job = Job()
        proc = subprocess.Popen(cmd, cwd=cwd, env=self.env(home), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0)
        job.assign(proc.pid)

        def read() -> None:
            for line in proc.stdout:
                if len(lines) < 2000:
                    lines.append(line.rstrip())

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        began = time.monotonic()
        outcome = "ok"
        try:
            while proc.poll() is None:
                if cancel.is_set():
                    outcome = "cancelled"
                    break
                if time.monotonic() - began > timeout:
                    outcome = "timeout"
                    break
                time.sleep(0.1)
        finally:
            if proc.poll() is None:
                kill_tree(proc, job)
            reader.join(timeout=5)
            try:
                proc.stdout.close()
            except OSError:
                pass
            job.close()
        return outcome, proc.returncode, "\n".join(lines)

    # ---- the Settings card ----

    def check(self) -> dict:
        base, found = self.base_command()
        home = home_of(self.cfg)
        out = {"ok": False, "error": "", "account": "", "plan": "", "version": "", "signedIn": False,
               "found": bool(base), "path": base[0] if base and not self.prefix else " ".join(base or []),
               "via": found if base and found and base[0] != found else "", "home": str(home or ""),
               "today": made_today(self.cfg, self.data_dir), "per_request": max(0, self.cfg.images_per_request),
               "login": dict(self.login)}
        off = home_problem(self.cfg)
        if off:
            return {**out, "ok": False, "off": True, "error": off}
        if not base:
            return {**out, "ok": False, "error": ("Codex was not found where codex_bin in config.local.toml says."
                                                  if self.cfg.codex_bin else
                                                  "The Codex CLI was not found. Install it (npm install -g @openai/codex), "
                                                  "or give its path as codex_bin in config.local.toml.")}
        try:
            outcome, code, said = self._run(base + ["--version"], home, 60)
        except OSError as exc:
            return {**out, "ok": False, "error": f"Codex did not start: {exc}"}
        version = next((m.group(0) for m in re.finditer(r"codex-cli \S+", said)), "")
        if outcome != "ok" or code != 0 or not version:
            return {**out, "ok": False, "error": "Codex did not start: " + (said.strip().splitlines() or [f"exit code {code}"])[-1]}
        account = who(home)
        if not account:
            return {**out, "ok": False, "version": version, "signedIn": False,
                    "error": f"Codex is not signed in to ChatGPT in {home}. Press Sign in."}
        return {**out, "ok": True, "version": version, "signedIn": True, "account": account["email"], "plan": account["plan"]}

    def sign_in(self, done=None) -> str | None:
        """Run `codex login` with the CODEX_HOME in use: it opens the browser and waits for the sign-in there.
        None when it started, else why not."""
        with self._lock:
            if self.login["state"] == "waiting":
                return "Codex is already waiting for the sign-in in your browser."
            off = home_problem(self.cfg)
            if off:
                return off
            base, _ = self.base_command()
            if not base:
                return "The Codex CLI was not found."
            home = home_of(self.cfg)
            try:
                home.mkdir(exist_ok=True)   # the folder the owner named; Codex wants it to be there
            except OSError as exc:
                return f"The Codex home {home} cannot be made: {exc}"
            self.login = {"state": "waiting", "error": "", "home": str(home)}
            self._login_cancel = threading.Event()
        cancel = self._login_cancel

        def work() -> None:
            try:
                outcome, code, said = self._run(base + ["login"], home, LOGIN_TIMEOUT, cancel)
            except OSError as exc:
                outcome, code, said = "error", None, str(exc)
            account = who(home)
            if outcome == "ok" and code == 0 and account:
                state = {"state": "done", "error": ""}
            elif outcome == "cancelled":
                state = {"state": "idle", "error": ""}
            elif outcome == "timeout":
                state = {"state": "failed", "error": "No sign-in came within ten minutes."}
            else:
                tail = [line for line in said.splitlines() if line.strip()][-1:]
                state = {"state": "failed", "error": "The sign-in did not finish" + (f": {tail[0]}" if tail else ".")}
            with self._lock:
                self.login = state
            if done:
                done()

        threading.Thread(target=work, name="codex-login", daemon=True).start()
        return None

    def stop_sign_in(self) -> None:
        self._login_cancel.set()

    # ---- one picture ----

    def make(self, prompt: str, cancel: threading.Event | None = None) -> tuple[Path, int]:
        """Have ChatGPT make one picture. Returns (the picture's path, how many it made): it is told to make
        one, and every one it made is counted by the caller. Raises CodexError, with how many it had made
        (CodexError.made) when it was stopped or ran out of time after making one."""
        off = home_problem(self.cfg)
        if off:
            raise CodexError(off)
        base, _ = self.base_command()
        if not base:
            raise CodexError("The Codex CLI is not on this PC, so ChatGPT cannot make pictures.")
        home = home_of(self.cfg)
        if not who(home):
            raise CodexError("Codex is not signed in to ChatGPT (Settings › ChatGPT › Sign in).")
        words = " ".join(str(prompt or "").split()).lstrip("-– ")
        if not words:
            raise CodexError("Say what the picture should show.")
        holder = tempfile.mkdtemp(prefix="linkedin-studio-codex-")   # an empty folder: nothing of the owner's
        try:
            outcome, code, said = self._run(base + ["exec", "--skip-git-repo-check", "--ephemeral", "-C", holder,
                                                    f"{words}\n\n{ONCE}"], home, MAKE_TIMEOUT, cancel, cwd=holder)
        except OSError as exc:
            raise CodexError(f"Codex did not start: {exc}") from None
        finally:
            shutil.rmtree(holder, ignore_errors=True)
        self._log(f"$ codex exec … ({len(words)} characters)\n{said[-4000:]}\n-> {outcome}, exit code {code}\n")
        session = _SESSION.search(said)
        folder = home / "generated_images" / session.group(1) if session else None
        made = sorted((p for p in folder.iterdir() if p.suffix.lower() in PICTURES), key=lambda p: p.stat().st_mtime) \
            if folder and folder.is_dir() else []
        if outcome == "cancelled":
            raise CodexError("Stopped.", made=len(made))
        if outcome == "timeout":
            raise CodexError(f"ChatGPT took longer than {MAKE_TIMEOUT} s, and was stopped.", made=len(made))
        if not made:
            tail = [line for line in said.splitlines() if line.strip()][-2:]
            raise CodexError("ChatGPT made no picture" + (": " + " / ".join(tail) if tail else "."))
        return made[0], len(made)

    def _log(self, text: str, name: str = "chatgpt.log") -> None:
        """A picture's run, beside the database (Gemini's in gemini.log)."""
        try:
            path = self.data_dir / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(f"--- {datetime.now():%Y-%m-%d %H:%M:%S}\n{text}")
        except OSError:
            pass


# ---- a picture for a LinkedIn post ----

def picture_prompt(prompt: str, shape: str) -> str:
    """The prompt the studio sends ChatGPT: what was asked for, and the studio's rules."""
    width, height = SHAPES[shape]
    words = " ".join(str(prompt or "").split())
    return (f"An illustration made for one LinkedIn post, {shape} ({width} x {height} pixels). It shows: {words} "
            "Rules: make it for this post. It is not text-heavy: no words in it, or a word or two at most. No real "
            "people's faces. Nothing in it is presented as a real photo: it is plainly an illustration.")


# With a key (Gemini's art: a JPG on the flat ground gemini.on_flat_ground asks for), the picture is first laid on a canvas
# of its own and that ground made clear (gemini.KEY_OUT), so it is cut as ChatGPT's clear ground is.
_FIT = """<!doctype html><meta charset="utf-8"><body><img id="i" src="{src}"><pre id="out"></pre><script>{keyout}
addEventListener("load", function () {{
  var img = document.getElementById("i"), out = document.getElementById("out");
  if (!img.naturalWidth) {{ out.textContent = "unreadable"; return; }}
  var W = {width}, H = {height}, s = Math.max(W / img.naturalWidth, H / img.naturalHeight);
  var sw = W / s, sh = H / s, from = img;
  if ({key}) {{
    from = document.createElement("canvas"); from.width = img.naturalWidth; from.height = img.naturalHeight;
    var k = from.getContext("2d", {{ willReadFrequently: true }}); k.drawImage(img, 0, 0);
    if (!keyOut(k, from.width, from.height)) {{ out.textContent = "no ground"; return; }}
  }}
  var c = document.createElement("canvas");
  c.width = W; c.height = H;
  var g = c.getContext("2d");
  g.imageSmoothingQuality = "high";
  g.drawImage(from, (img.naturalWidth - sw) / 2, (img.naturalHeight - sh) / 2, sw, sh, 0, 0, W, H);
  img.remove();
  out.textContent = c.width + "x" + c.height + " " + c.toDataURL("image/png");
}});
</script>"""


def find_browser(cfg: Config) -> str | None:
    """Chrome, then Edge, as the launcher finds the one the studio's window opens in."""
    from launch import find_browser as found   # the launcher's own lookup: one way to find it

    return found(cfg.browser_path)


def fit(body: bytes, mime: str, shape: str, browser: str, key: bool = False) -> tuple[bytes, int, int]:
    """The picture cropped to fill LinkedIn's size for this shape and scaled to it, as a PNG: (its bytes, width, height).
    With `key` (Gemini's art), its flat ground is made clear first; one whose edge is not one flat colour is refused."""
    width, height = SHAPES[shape]
    folder = tempfile.mkdtemp(prefix="linkedin-studio-picture-")
    try:
        page = Path(folder) / "fit.html"
        src = f"data:{mime};base64,{base64.b64encode(body).decode('ascii')}"
        page.write_text(_FIT.format(src=html.escape(src), width=width, height=height,
                                    keyout=gemini.KEY_OUT if key else "", key="true" if key else "false"), encoding="utf-8")
        done = subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                               "--no-default-browser-check", "--disable-extensions", "--mute-audio",
                               f"--user-data-dir={Path(folder) / 'profile'}", "--dump-dom", "--virtual-time-budget=10000",
                               page.as_uri()],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
                              stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0)
    except subprocess.TimeoutExpired:
        raise CodexError("the browser took longer than 90 s") from None
    except OSError as exc:
        raise CodexError(f"the browser did not start: {exc}") from None
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    found = re.search(r'<pre id="out">(\d+)x(\d+) data:image/png;base64,([A-Za-z0-9+/=]+)</pre>', done.stdout or "")
    if '<pre id="out">no ground</pre>' in (done.stdout or ""):
        raise CodexError("its ground is not one flat colour, so it can't be cut out")
    if not found:
        raise CodexError("the picture could not be read")
    png = base64.b64decode(found.group(3))
    if not png.startswith(PNG_SIGNATURE):
        raise CodexError("the browser did not make a PNG")
    return png, int(found.group(1)), int(found.group(2))


def _mime(path: Path) -> str:
    suffix = path.suffix.lower()
    return "image/png" if suffix == ".png" else "image/jpeg" if suffix in (".jpg", ".jpeg") else "image/webp"


# ---- what the studio calls ----

_studio: dict = {"codex": None, "gemini": None, "local": None, "example": None}


def configure(cfg: Config, data_dir: Path = DATA_DIR, prefix: list[str] | None = None,
              local: Path | None = None, example: Path | None = None, agy: list[str] | None = None) -> Codex:
    """Use these settings for ChatGPT's and Gemini's pictures: create_app calls it with the app's own (data_dir beside
    its database). Tests give their own settings, a stand-in Codex as the prefix, a stand-in agy as `agy`, and their
    own config files for set_codex_home and set_gemini_bin. Until it is called, pictures are off and nothing is read."""
    for old in (_studio["codex"], _studio["gemini"]):
        if old is not None:
            old.stop_sign_in()
    made = Codex(cfg, data_dir, prefix)
    drawer = gemini.Gemini(program=lambda: made.cfg.gemini_bin, prefix=agy, log=lambda text: made._log(text, "gemini.log"))
    _studio.update(codex=made, gemini=drawer, local=local, example=example)
    _card.update(card=None, at=0.0, checking=False)
    return made


def _current() -> Codex | None:
    return _studio["codex"]


def _gemini() -> gemini.Gemini | None:
    return _studio["gemini"]


def chatgpt_ready() -> bool:
    """Can a run offer make_image now: a Codex home named, pictures allowed, the CLI found, someone signed in,
    a browser to fit the picture with. Nothing is run to say so."""
    studio = _current()
    if studio is None:
        return False
    cfg = studio.cfg
    return (cfg.images_per_request > 0 and not home_problem(cfg) and bool(studio.base_command()[0])
            and bool(who(home_of(cfg))) and bool(find_browser(cfg)))


def chatgpt_status() -> dict:
    """Settings › ChatGPT: ok, error, account and plan (who is signed in: email and plan only, never a token),
    home, today (pictures made), per_request; also version, found, path, via, signedIn, login and ready."""
    studio = _current()
    if studio is None:
        return {"ok": False, "ready": False, "error": NOT_SET_UP, "account": "", "plan": "", "home": "", "today": 0,
                "per_request": 0}
    card = studio.check()
    if card["ok"] and card["per_request"] <= 0:
        card = {**card, "ok": False, "error": "ChatGPT's pictures are off: images_per_request is 0 in config.local.toml."}
    if card["ok"] and not find_browser(studio.cfg):
        card = {**card, "ok": False, "error": "Neither Chrome nor Edge was found, so a picture cannot be fitted to "
                                              "LinkedIn's size (browser_path in config.local.toml)."}
    return {**card, "ready": bool(card["ok"])}


def chatgpt_sign_in() -> str | None:
    """Start `codex login` with the Codex home in use. None when it started, else why not."""
    studio = _current()
    return NOT_SET_UP if studio is None else studio.sign_in()


def chatgpt_stop_sign_in() -> None:
    """Stop waiting for a sign-in."""
    studio = _current()
    if studio is not None:
        studio.stop_sign_in()


def set_codex_home(home: str) -> None:
    """Keep the Codex home the owner named as codex_home in config.local.toml (empty: pictures off), and use it.
    Raises CodexError, in plain words."""
    studio = _current()
    if studio is None:
        raise CodexError(NOT_SET_UP)
    text = str(home or "").strip().strip('"').strip()
    if text and (any(ord(ch) < 32 for ch in text) or not Path(text).is_absolute() or not Path(text).parent.is_dir()):
        raise CodexError("The Codex home is a folder's whole path, like C:\\Users\\you\\.codex-personal.")
    try:
        paths.save({"codex_home": text}, _studio["local"], _studio["example"])
    except paths.ConfigError as exc:
        raise CodexError(str(exc)) from None
    studio.stop_sign_in()   # a sign-in still waiting was for the old home
    studio.cfg = dataclasses.replace(studio.cfg, codex_home=text)


def gemini_ready() -> bool:
    """Can Gemini draw a picture now, as far as is known without running agy: pictures allowed, agy found, not known to
    be signed out or spent, a browser to fit the picture with."""
    studio, drawer = _current(), _gemini()
    return (studio is not None and drawer is not None and studio.cfg.images_per_request > 0 and not drawer.ready()
            and bool(find_browser(studio.cfg)))


def pictures_ready() -> bool:
    """Can a run offer make_image (and draw a carousel's art): ChatGPT or Gemini can draw."""
    return chatgpt_ready() or gemini_ready()


_card: dict = {"card": None, "at": 0.0, "checking": False}   # Settings › Gemini's last reading of agy
_card_lock = threading.Lock()


def _read_gemini() -> None:
    """Read agy's sign-in and allowance for Settings › Gemini (`agy usage`: several seconds)."""
    drawer = _gemini()
    try:
        card = drawer.check() if drawer is not None else None
    finally:
        with _card_lock:
            _card.update(card=card, at=time.monotonic(), checking=False)


def gemini_status(wait: bool = False) -> dict:
    """Settings › Gemini: found (and where: `named` is what config.local.toml names, "" for found by itself), signed in,
    what is left of the plan's allowance (each with when it renews), pictures made today, the sign-in's window; also
    ready. Who is signed in and the allowance are as last read: read again in the background when older than CARD_FRESH
    (`checking` meanwhile), or at once with `wait`."""
    studio, drawer = _current(), _gemini()
    if studio is None or drawer is None:
        return {"ok": False, "ready": False, "found": False, "path": "", "named": "", "signedIn": False, "limits": [],
                "error": NOT_SET_UP, "today": 0, "per_request": 0, "checking": False, "login": {"state": "idle", "error": ""}}
    with _card_lock:
        start = not _card["checking"] and (_card["card"] is None or time.monotonic() - _card["at"] > CARD_FRESH)
        if start or wait:
            _card["checking"] = True
    if wait:
        _read_gemini()
    elif start:
        threading.Thread(target=_read_gemini, name="gemini-card", daemon=True).start()
    base, found = drawer.command()
    read = _card["card"] or {"ok": False, "signedIn": False, "limits": [], "error": ""}
    card = {**read, "found": bool(base), "path": found if base and not drawer.prefix else " ".join(base or []),
            "named": studio.cfg.gemini_bin, "checking": _card["checking"], "login": dict(drawer.login),
            "today": made_today(studio.cfg, studio.data_dir, "gemini"), "per_request": max(0, studio.cfg.images_per_request)}
    if not base:
        card = {**card, "ok": False, "signedIn": False, "limits": [],
                "error": gemini.MISSING if not studio.cfg.gemini_bin else
                "agy was not found where gemini_bin in config.local.toml says: give the path to its agy.exe."}
    if card["ok"] and card["per_request"] <= 0:
        card = {**card, "ok": False, "error": "Pictures are off: images_per_request is 0 in config.local.toml."}
    if card["ok"] and not find_browser(studio.cfg):
        card = {**card, "ok": False, "error": "Neither Chrome nor Edge was found, so a picture cannot be fitted to "
                                              "LinkedIn's size (browser_path in config.local.toml)."}
    return {**card, "ready": bool(card["ok"])}


def gemini_sign_in() -> str | None:
    """Open agy in a window of its own, for the owner to sign in to Google there; once it is closed, Settings reads it
    again. None when it opened, else why not."""
    drawer = _gemini()

    def read_again() -> None:
        with _card_lock:
            _card["at"] = 0.0

    return NOT_SET_UP if drawer is None else drawer.sign_in(done=read_again)


def gemini_stop_sign_in() -> None:
    """Stop waiting for Gemini's sign-in: its window is closed."""
    drawer = _gemini()
    if drawer is not None:
        drawer.stop_sign_in()


def set_gemini_bin(program: str) -> None:
    """Keep where agy is, as gemini_bin in config.local.toml (empty: found by itself), and use it. Raises CodexError, in
    plain words."""
    studio = _current()
    if studio is None:
        raise CodexError(NOT_SET_UP)
    text = str(program or "").strip().strip('"').strip()
    if text and (any(ord(ch) < 32 for ch in text) or not gemini.find(text)):
        raise CodexError("There is no agy at that path: give the whole path to its agy.exe.")
    try:
        paths.save_values({"gemini_bin": text}, _studio["local"], _studio["example"])
    except paths.ConfigError as exc:
        raise CodexError(str(exc)) from None
    gemini_stop_sign_in()   # a sign-in window still open was for the old program
    studio.cfg = dataclasses.replace(studio.cfg, gemini_bin=text)
    with _card_lock:
        _card["at"] = 0.0   # read again, from the program named now


def make_picture(prompt: str, shape: str, cancel=None, owner=None, art: bool = False) -> tuple[bytes, int, int, str, str, str]:
    """One picture for a post, the studio's rules added to the prompt, fitted to LinkedIn's size, drawn as the owner's
    rule says (gemini.side_by_side): ChatGPT and Gemini at once and the owner picking one in the post's chat (`owner`, the
    job the pick shows under; ChatGPT's when no pick comes in time), or the one that can, alone (with no `owner`, ChatGPT,
    and Gemini when ChatGPT can't). `art`: a carousel's sticker, drawn on a clear ground (Gemini's asked for a flat ground,
    made clear). `cancel`: a threading.Event-like object; set, it stops both at once. Every picture made is counted, the
    one not picked too, and one a Stop or the time limit cut off. Returns (its bytes, width, height, MIME type, who drew it,
    what became of the other, in a sentence or ""). Raises CodexError, in the owner's words."""
    studio, drawer = _current(), _gemini()
    if studio is None or drawer is None:
        raise CodexError(NOT_SET_UP)
    cfg = studio.cfg
    if shape not in SHAPES:
        raise CodexError("A picture is landscape (1200 x 627) or square (1080 x 1080).")
    if cfg.images_per_request <= 0:
        raise CodexError("Pictures are off: images_per_request is 0 in config.local.toml.")
    browser = find_browser(cfg)
    if not browser:   # before either spends its allowance on a picture that could not be fitted
        raise CodexError("Neither Chrome nor Edge was found, so a picture cannot be fitted to LinkedIn's size.")
    brief = picture_prompt(prompt, shape)
    holder = Path(tempfile.mkdtemp(prefix="linkedin-studio-pictures-"))
    sizes: dict = {}

    def keep(by: str, body: bytes, mime: str) -> Path:
        try:
            png, width, height = fit(body, mime, shape, browser, key=art and by == "gemini")
        except CodexError as exc:
            raise CodexError(f"{gemini.NAMES[by]} made the picture, but it could not be fitted to LinkedIn's size: "
                             f"{exc}") from None
        path = holder / f"{by}.png"
        path.write_bytes(png)
        sizes[by] = (width, height)
        return path

    def chatgpt() -> Path:
        many = 0
        try:
            made, many = studio.make(brief, cancel)
        except CodexError as exc:
            many = exc.made   # made before a Stop or the time limit: it spent the allowance all the same
            raise
        finally:
            if many:
                count(cfg, many, studio.data_dir)
        try:
            return keep("chatgpt", made.read_bytes(), _mime(made))
        except OSError as exc:
            raise CodexError(f"ChatGPT made the picture, but it could not be read: {exc}") from None

    def gemini_() -> Path:
        drawn, many, mime = holder / "gemini-drawn", 0, ""
        try:
            many, mime = drawer.make(gemini.on_flat_ground(brief) if art else brief, drawn, cancel, ASPECTS[shape])
        except gemini.GeminiError as exc:
            many = exc.made
            raise
        finally:
            if many:
                count(cfg, many, studio.data_dir, "gemini")
        return keep("gemini", drawn.read_bytes(), mime)

    home = home_of(cfg)
    chatgpt_why = (home_problem(cfg) or ("" if studio.base_command()[0] else "The Codex CLI is not on this PC.")
                   or ("" if who(home) else "Codex is not signed in to ChatGPT (Settings › ChatGPT › Sign in)."))
    try:
        by, path, said = gemini.side_by_side((chatgpt_why, chatgpt), (drawer.ready(), gemini_), owner=owner,
                                             words=" ".join(str(prompt or "").split())[:160],
                                             kind="art" if art else "picture", cancel=cancel)
        width, height = sizes[by]
        return path.read_bytes(), width, height, "image/png", by, said
    except gemini.PictureError as exc:
        raise CodexError(str(exc)) from None
    finally:
        shutil.rmtree(holder, ignore_errors=True)
