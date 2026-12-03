"""Gemini's pictures, beside ChatGPT's: Google's Antigravity CLI (agy), signed in as the owner's Google plan.

One definition, the same file byte for byte in Website Studio and LinkedIn Studio (with tests/test_gemini.py and
tests/fake_agy.py): change one, copy it to the other. Nothing studio-specific is in it: each studio passes in where its
settings say agy is, its log, how it draws ChatGPT's picture, and the file it makes of each picture.

The owner's word, 3 Dec 2026: "can we side by side have gemini too, as we have chatgpt go account which have very less
limit, and i have google/gemini pro account … if both have limit they both reply with theirs i can chose bw them, or if
codex limit goes away we can still have the gemini to have our back!" So a picture is drawn as side_by_side says: when
both can, ChatGPT and Gemini draw at once and the owner picks one in the studio, and the studio waits for that pick however
long it takes (their word, 4 Dec 2026: no timer picks for them); when one can't (not on this PC, not signed in, its allowance used up, busy), the other draws alone.

How agy draws, as tried on the owner's PC on 3 Dec 2026 (agy 1.5.23):

    agy -p "<prompt>" --output-format json --mode accept-edits --sandbox --print-timeout <n>s

in an empty folder of its own, with nothing on stdin. It prints one JSON object (conversation_id, status, response,
duration_seconds, usage). Its agent hands the drawing to an image-generator subagent (Nano Banana 2,
gemini-3.1-flash-image), whose pictures are JPGs saved only in <HOME>/brain/<conversation_id>/, never where it is asked
to save them: the picture is taken from there (the newest, when it made more than the one asked; the copies under
.system_generated are not looked at), and then that run's own folder is deleted, and only that one. Left to itself it
refines its picture into three, so the prompt asks for one (ONCE). Now and then Google has no room for the image model:
the run still says SUCCESS, its response "UNAVAILABLE (code 503): No capacity available …", and no picture. It is tried
again (ATTEMPTS in all, WAIT seconds apart) and then said to be busy.

Its sign-in is the owner's Google account, which agy keeps in Windows' Credential Manager, signed in once in a window of
its own (Gemini.sign_in): never an API key. agy reads keys and cloud credentials from its environment, so none reach it
(KEEP_OUT): the plan's sign-in is the only one it can use, and nothing is ever billed. `agy usage --json` says what is
left of the plan's two allowances (a weekly and a five-hour limit), and whether anyone is signed in; it takes several
seconds, so its last answer is kept (Gemini.ready reads it), read afresh by Settings' check and before each picture.

A piece of a design's art ChatGPT draws on a clear ground. Gemini's JPG has none, so it is asked for a flat ground of a
colour the piece does not use (on_flat_ground), and the studio's canvas makes that ground clear (KEY_OUT, run in the
studio's own headless browser).
"""
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

HOME = Path.home() / ".gemini" / "antigravity-cli"   # where agy keeps its conversations; tests name a folder of their own
ATTEMPTS = 3          # tries of a picture while Google is busy
WAIT = 10             # seconds between them
MAKE_TIMEOUT = 300    # seconds one picture may take, every try and the allowance's read included
USAGE_TIMEOUT = 60    # seconds `agy usage` may take
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SHOW = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)   # the sign-in's window; tests keep it hidden
NAMES = {"chatgpt": "ChatGPT", "gemini": "Gemini"}
ASPECTS = ("1:1", "3:2", "2:3", "4:3", "3:4", "16:9", "9:16", "4:5", "5:4", "21:9")
PICTURES = (".jpg", ".jpeg", ".png", ".webp")
_CONVERSATION = re.compile(r"[0-9A-Za-z][0-9A-Za-z-]{7,63}")
# Never in agy's environment: a key, token, secret or credential of any kind (it reads GEMINI_API_KEY and Google's cloud
# credentials, and would bill them), and its own and Google's switches, which could point it at another account.
KEEP_OUT = re.compile(r"^(GEMINI|GOOGLE|AGY|ANTIGRAVITY|JETSKI|CLOUDSDK|GCLOUD|VERTEX)_|API_?KEY|TOKEN|SECRET|CREDENTIAL|"
                      r"PASSWORD", re.I)
ONCE = ("Use your image generation tool to make exactly one image from the brief below. Ask for it once and keep the "
        "first image: do not review, refine, edit or regenerate it, and do not make a second version (tell the image "
        "generator the same). Do not write any code, do not run any commands, and do not create, save, copy or move any "
        "files yourself. When the image is made, reply with the single word done.")
MISSING = ("Gemini's program, agy (Google's Antigravity CLI), is not on this PC. Install it, or give the path to its "
           "agy.exe in Settings › Gemini.")
SIGNED_OUT = "Gemini is not signed in: press Sign in under Settings › Gemini, and sign in to Google in the window it opens."
_BUSY = re.compile(r"\b503\b|UNAVAILABLE|no capacity|overloaded", re.I)
_SPENT = re.compile(r"\b429\b|RESOURCE_EXHAUSTED|quota|rate.?limit|limit (?:reached|exceeded)|out of credits", re.I)
_OUT = re.compile(r"not (?:signed|logged) in|sign in|log ?in|unauthenticated|not authenticated|\b401\b|credential", re.I)
_TRANSPARENT = re.compile(r"on an? (?:fully |completely )?(?:transparent|clear) (?:background|ground)", re.I)
# A flat ground for a piece Gemini draws (on_flat_ground), each with the words that name a colour near it: the first that
# the brief names least is used.
GROUNDS = (
    ("pure green (#00FF00)", r"green|lime|mint|sage|emerald|olive|teal|jade|leaf|leaves|basil|cactus|matcha|pistachio|"
                             r"avocado|pine|moss|grass|herbs?|lettuce|spinach|coriander|cilantro|cucumber|kiwi|broccoli"),
    ("pure magenta (#FF00FF)", r"magenta|fuchsia|pink|rose|berry|berries|raspberry|beetroot|orchid|plum|lilac|violet|"
                               r"purple|lavender"),
    ("pure blue (#0000FF)", r"blue|navy|indigo|denim|sky|ocean|sea|cobalt|sapphire|blueberry"),
)


class GeminiError(RuntimeError):
    """A picture Gemini could not make, in the owner's words. `kind`: missing, signed-out, limit, busy, stopped, timeout
    or failed. `made`: how many pictures it made all the same (each spent the allowance, and is counted)."""

    def __init__(self, message, kind="failed", made=0):
        super().__init__(message)
        self.kind = kind
        self.made = made


class PictureError(RuntimeError):
    """Neither ChatGPT nor Gemini drew the picture (side_by_side), with each one's reason."""


def find(named=""):
    """agy.exe: where the settings name it ("" when nothing is there), else found by itself, on PATH or where its
    installer puts it (%LOCALAPPDATA%\\agy\\bin\\agy.exe); "" when it is not on this PC. Only the program itself: a
    .cmd or .bat would have cmd.exe read the prompt."""
    named = str(named or "").strip().strip('"').strip()
    if named:
        return named if Path(named).is_file() and Path(named).suffix.lower() not in (".cmd", ".bat") else ""
    on_path = shutil.which("agy.exe" if os.name == "nt" else "agy")
    if on_path:
        return on_path
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    usual = local / "agy" / "bin" / ("agy.exe" if os.name == "nt" else "agy")
    return str(usual) if usual.is_file() else ""


def environment():
    """The studio's environment for agy, with every key, token and credential left out (KEEP_OUT)."""
    return {k: v for k, v in os.environ.items() if not KEEP_OUT.search(k)}


def _kill(proc):
    """agy and everything it started."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    try:
        proc.kill()
        proc.wait(timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _reply(out):
    """agy's JSON answer: the last line of its output that is a JSON object ({} when none is)."""
    for line in reversed(out.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                found = json.loads(line)
            except ValueError:
                continue
            if isinstance(found, dict):
                return found
    return {}


def _limits(reply):
    """The plan's allowances in `agy usage --json`'s answer: [{"name", "window", "left" (0 to 1), "resets"}]."""
    command = reply.get("command") if isinstance(reply.get("command"), dict) else {}
    data = command.get("data") if isinstance(command.get("data"), dict) else {}
    out = []
    for group in data.get("groups") if isinstance(data.get("groups"), list) else []:
        for bucket in group.get("buckets") if isinstance(group, dict) and isinstance(group.get("buckets"), list) else []:
            left = bucket.get("remaining_fraction") if isinstance(bucket, dict) else None
            if isinstance(left, (int, float)) and not isinstance(left, bool):
                out.append({"name": str(bucket.get("name") or "")[:80], "window": str(bucket.get("window") or "")[:20],
                            "left": max(0.0, min(1.0, float(left))), "resets": str(bucket.get("reset_time") or "")[:40]})
    return out


def when(stamp):
    """A time agy gives (UTC, ISO) as the owner reads it, in this PC's time: "Thu 10 Dec, 3:14 pm"; "" when unreadable."""
    try:
        at = datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).astimezone()
    except ValueError:
        return ""
    return f"{at:%a} {at.day} {at:%b}, {at.hour % 12 or 12}:{at:%M} {'am' if at.hour < 12 else 'pm'}"


def _sniff(data):
    """A picture's MIME type, by its bytes ("" for none that is a picture)."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


def on_flat_ground(brief):
    """A brief that asks for a clear ground (ChatGPT's art), as Gemini is asked for it: a JPG has no clear ground, so on a
    flat ground of the colour its words name least (green, else magenta, else blue), which the studio then makes clear
    (KEY_OUT). A brief that says nothing of its ground is given one."""
    words = " ".join(str(brief or "").split())
    name = min(GROUNDS, key=lambda ground: len(re.findall(rf"\b(?:{ground[1]})\b", words, re.I)))[0]
    ground = (f"on a perfectly flat, solid, uniform {name} background that fills the whole image edge to edge: no "
              "gradient, texture, shadow, vignette or scenery in the background, and that colour nowhere in the subject")
    return _TRANSPARENT.sub(ground, words) if _TRANSPARENT.search(words) else f"{words} Draw it {ground}."


# Gemini's art, drawn on a flat ground of one colour (on_flat_ground), made clear in a canvas: keyOut(context, width,
# height) on a 2D context holding the picture. The ground is the colour round its edge; when the edge is not one flat
# colour it returns false and changes nothing. What is of the ground's colour and joins the edge, or shows through a
# hole, goes clear; the rim where the drawing blends into it (up to RIM pixels deep) goes part clear by how much of the
# ground's colour it holds, and that colour is taken out of it, so no fringe of the ground is left round the drawing.
KEY_OUT = """
function keyOut(g, w, h) {
  var image = g.getImageData(0, 0, w, h), d = image.data, n = w * h, edge = [], i, p, k;
  for (i = 0; i < w; i++) edge.push(i, (h - 1) * w + i);
  for (i = 1; i < h - 1; i++) edge.push(i * w, i * w + w - 1);
  var mid = [0, 1, 2].map(function (c) {
    var v = edge.map(function (q) { return d[q * 4 + c]; }).sort(function (a, b) { return a - b; });
    return v[v.length >> 1];
  });
  var far = new Float32Array(n);
  for (p = 0; p < n; p++) {
    var dr = d[p * 4] - mid[0], dg = d[p * 4 + 1] - mid[1], db = d[p * 4 + 2] - mid[2];
    far[p] = Math.sqrt(dr * dr + dg * dg + db * db);
  }
  var flat = 0;
  for (i = 0; i < edge.length; i++) if (far[edge[i]] < 40) flat++;
  if (flat < edge.length * 0.9) return false;
  // the ground's own channels (high) against the others (low): how much of the ground's colour a pixel holds
  var high = [0, 1, 2].filter(function (c) { return mid[c] >= 128; }), low = [0, 1, 2].filter(function (c) { return mid[c] < 128; });
  function excess(r, gr, b) {
    var px = [r, gr, b], top = 255, bottom = 0, j;
    for (j = 0; j < high.length; j++) top = Math.min(top, px[high[j]]);
    for (j = 0; j < low.length; j++) bottom = Math.max(bottom, px[low[j]]);
    return top - bottom;
  }
  var tint = high.length && low.length ? excess(mid[0], mid[1], mid[2]) : 0;
  var CLEAR = 70, HOLE = 40, SOLID = 160, RIM = 3, state = new Uint8Array(n), stack = [];
  for (i = 0; i < edge.length; i++) if (far[edge[i]] < CLEAR && !state[edge[i]]) { state[edge[i]] = 1; stack.push(edge[i]); }
  for (p = 0; p < n; p++) if (far[p] < HOLE && !state[p]) { state[p] = 1; stack.push(p); }
  while (stack.length) {
    p = stack.pop();
    var x = p % w, y = (p - x) / w;
    if (x > 0 && !state[p - 1] && far[p - 1] < CLEAR) { state[p - 1] = 1; stack.push(p - 1); }
    if (x < w - 1 && !state[p + 1] && far[p + 1] < CLEAR) { state[p + 1] = 1; stack.push(p + 1); }
    if (y > 0 && !state[p - w] && far[p - w] < CLEAR) { state[p - w] = 1; stack.push(p - w); }
    if (y < h - 1 && !state[p + w] && far[p + w] < CLEAR) { state[p + w] = 1; stack.push(p + w); }
  }
  for (var ring = 0; ring < RIM; ring++) {
    var next = [];
    for (p = 0; p < n; p++) {
      if (state[p]) continue;
      var x2 = p % w, y2 = (p - x2) / w;
      if ((x2 > 0 && state[p - 1]) || (x2 < w - 1 && state[p + 1]) || (y2 > 0 && state[p - w]) || (y2 < h - 1 && state[p + w])) next.push(p);
    }
    next.forEach(function (q) { state[q] = 2; });
  }
  for (p = 0; p < n; p++) {
    if (state[p] === 1) { d[p * 4 + 3] = 0; continue; }
    if (state[p] !== 2) continue;
    var a = tint >= 60 ? 1 - excess(d[p * 4], d[p * 4 + 1], d[p * 4 + 2]) / tint : (far[p] - CLEAR) / (SOLID - CLEAR);
    a = Math.max(0, Math.min(1, a));
    if (a >= 1) continue;
    for (k = 0; k < 3; k++) d[p * 4 + k] = Math.max(0, Math.min(255, Math.round((d[p * 4 + k] - (1 - a) * mid[k]) / Math.max(a, 0.05))));
    d[p * 4 + 3] = Math.round(a * 255);
  }
  g.putImageData(image, 0, 0);
  return true;
}
"""


class Gemini:
    """Runs agy: whether it is here and signed in, what is left of the allowance, one picture, the sign-in's window.
    `program`: what the studio's settings name as agy ("" for found by itself), asked each time; `prefix`: a stand-in, for
    tests; `log`: where each run is written down."""

    def __init__(self, program=None, prefix=None, log=None):
        self.program = program or (lambda: "")
        self.prefix = prefix
        self.log = log or (lambda text: None)
        self._lock = threading.Lock()
        self.login = {"state": "idle", "error": ""}   # idle | waiting | done | failed
        self._window = None
        self._state = None   # the last `agy usage`: {"signed_in": True, False or None (unknown), "limits", "error"}

    def command(self):
        """(agy as a command, or None; where it is, as the owner reads it)."""
        if self.prefix:
            return list(self.prefix), "a stand-in"
        found = find(self.program())
        return ([found] if found else None), found

    def _run(self, args, timeout, cancel=None, cwd=None):
        """(outcome, exit code, output, errors): outcome is ok, timeout or cancelled. On a stop, agy and everything it
        started are closed."""
        base, _ = self.command()
        cancel = cancel or threading.Event()
        proc = subprocess.Popen(base + list(args), cwd=cwd, env=environment(), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                errors="replace", creationflags=NO_WINDOW)
        said = {"out": [], "err": []}

        def read(stream, into):
            for line in stream:
                if len(into) < 4000:
                    into.append(line.rstrip("\n"))

        readers = [threading.Thread(target=read, args=(proc.stdout, said["out"]), daemon=True),
                   threading.Thread(target=read, args=(proc.stderr, said["err"]), daemon=True)]
        for reader in readers:
            reader.start()
        began, outcome = time.monotonic(), "ok"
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
            _kill(proc)
            for reader in readers:
                reader.join(timeout=5)
            for stream in (proc.stdout, proc.stderr):
                try:
                    stream.close()
                except OSError:
                    pass
        return outcome, proc.returncode, "\n".join(said["out"]), "\n".join(said["err"])

    # ---- its sign-in and its allowance ----

    def usage(self):
        """Reads `agy usage --json` (several seconds): {"signed_in": True, False or None (it could not say), "limits":
        [{"name", "window", "left", "resets"}], "error": why not, in words}, kept for ready()."""
        if not self.command()[0]:
            state = {"signed_in": False, "limits": [], "error": MISSING}
        else:
            holder = tempfile.mkdtemp(prefix="studio-agy-")
            try:
                outcome, code, out, err = self._run(["usage", "--json"], USAGE_TIMEOUT, cwd=holder)
            except OSError as exc:
                outcome, code, out, err = "error", None, "", str(exc)
            finally:
                shutil.rmtree(holder, ignore_errors=True)
            reply = _reply(out)
            limits = _limits(reply)
            words = " ".join(str(reply.get("response") or err or out or "").split())[:300]
            if outcome == "ok" and reply.get("status") == "SUCCESS" and limits:
                state = {"signed_in": True, "limits": limits, "error": ""}
            elif _OUT.search(words):
                state = {"signed_in": False, "limits": [], "error": SIGNED_OUT}
            elif outcome == "timeout":
                state = {"signed_in": None, "limits": [], "error": f"agy did not say what is left within {USAGE_TIMEOUT} s."}
            else:
                state = {"signed_in": None, "limits": [], "error": "agy did not say what is left of the allowance"
                                                                   + (f": {words}" if words else f" (exit code {code}).")}
        self._state = state
        return dict(state)

    def ready(self):
        """Why Gemini can't draw now, from what is known without running agy ("" when it can, or when nothing is known
        yet: make() reads the allowance first)."""
        if not self.command()[0]:
            return MISSING
        state = self._state
        if not state:
            return ""
        if state["signed_in"] is False:
            return state["error"] or SIGNED_OUT
        spent = [limit for limit in state["limits"] if limit["left"] <= 0]
        if spent:
            later = max(spent, key=lambda limit: limit["resets"])
            renews = when(later["resets"])
            return (f"Gemini's {later['name'].lower().replace(' remaining', '') or 'allowance'} is used up"
                    + (f" until {renews}." if renews else "."))
        return ""

    def check(self):
        """Settings › Gemini: {"found", "path", "ok", "signedIn", "limits" (each with "renews" in words), "error",
        "login"}. Runs `agy usage`."""
        base, found = self.command()
        out = {"found": bool(base), "path": found if base and not self.prefix else " ".join(base or []), "ok": False,
               "signedIn": False, "limits": [], "error": "", "login": dict(self.login)}
        if not base:
            return {**out, "error": (MISSING if not self.program() else
                                     "agy was not found where the settings say: give the path to its agy.exe.")}
        state = self.usage()
        limits = [{**limit, "renews": when(limit["resets"])} for limit in state["limits"]]
        out.update(signedIn=state["signed_in"] is True, limits=limits, login=dict(self.login))
        if state["signed_in"] is not True:
            return {**out, "error": state["error"]}
        spent = self.ready()
        return {**out, "ok": not spent, "error": spent}

    def sign_in(self, done=None):
        """Opens agy in a window of its own (SHOW) in an empty folder, for the owner to sign in to Google there, once:
        agy keeps the sign-in in Windows' Credential Manager. Once they close the window, who is signed in is read again
        and `done` called. None when the window opened, else why not."""
        with self._lock:
            if self.login["state"] == "waiting":
                return "The Gemini window is already open: sign in there, then close it."
            base, _ = self.command()
            if not base:
                return MISSING
            holder = tempfile.mkdtemp(prefix="studio-agy-signin-")
            try:
                window = subprocess.Popen(base, cwd=holder, env=environment(), creationflags=SHOW)
            except OSError as exc:
                shutil.rmtree(holder, ignore_errors=True)
                return f"agy did not start: {exc}"
            self._window = window
            self.login = {"state": "waiting", "error": ""}

        def work():
            window.wait()
            shutil.rmtree(holder, ignore_errors=True)
            state = self.usage()
            with self._lock:
                self._window = None
                if self.login["state"] == "waiting":
                    self.login = ({"state": "done", "error": ""} if state["signed_in"] else
                                  {"state": "failed", "error": "The window closed with no sign-in. " + (state["error"] or "")})
            self.log(f"$ agy (the sign-in's window) -> signed in: {state['signed_in']}\n")
            if done:
                done()

        threading.Thread(target=work, name="agy-sign-in", daemon=True).start()
        return None

    def stop_sign_in(self):
        """Stop waiting for a sign-in: its window is closed."""
        with self._lock:
            window = self._window
            if self.login["state"] == "waiting":
                self.login = {"state": "idle", "error": ""}
        if window is not None:
            _kill(window)

    # ---- one picture ----

    def make(self, brief, into, cancel=None, aspect="1:1"):
        """One picture of `brief`, drawn by Gemini and written to `into` as it made it (a JPG). Returns (how many it made,
        the picture's MIME type). The allowance is read first, so nothing is asked of a spent plan or of no sign-in; a
        busy image model is tried again. Raises GeminiError (missing, signed-out, limit, busy, stopped, timeout or
        failed), with how many it made all the same."""
        words = " ".join(str(brief or "").split()).lstrip("-– ")
        if not words:
            raise GeminiError("Say what the picture should show.")
        if aspect not in ASPECTS:
            raise GeminiError(f"A picture's shape is one of {', '.join(ASPECTS)}.")
        cancel = cancel or threading.Event()
        deadline = time.monotonic() + MAKE_TIMEOUT
        if not self.command()[0]:
            raise GeminiError(MISSING, "missing")
        state = self.usage()
        if cancel.is_set():
            raise GeminiError("Stopped.", "stopped")
        why = self.ready()
        if why:
            raise GeminiError(why, "signed-out" if state["signed_in"] is False else "limit")
        prompt = f"{ONCE}\n\nAspect ratio: {aspect}.\n\nBRIEF:\n{words}"
        made, said, tried = 0, "", 0
        for attempt in range(ATTEMPTS):
            left = deadline - time.monotonic()
            if left <= 0:
                break
            tried += 1
            holder = tempfile.mkdtemp(prefix="studio-agy-")   # an empty folder: nothing of the owner's is in reach
            began = time.time()
            try:
                outcome, code, out, err = self._run(["-p", prompt, "--output-format", "json", "--mode", "accept-edits",
                                                     "--sandbox", "--print-timeout", f"{max(1, int(left))}s"],
                                                    left, cancel, cwd=holder)
            except OSError as exc:
                raise GeminiError(f"agy did not start: {exc}", "failed", made) from None
            finally:
                shutil.rmtree(holder, ignore_errors=True)
            reply = _reply(out)
            said = " ".join(str(reply.get("response") or err or out or "").split())
            self.log(f"$ agy -p … ({len(words)} characters, try {attempt + 1})\n{out[-3000:]}\n{err[-1500:]}\n"
                     f"-> {outcome}, exit code {code}\n")
            conversation = str(reply.get("conversation_id") or "") or self._found(Path(holder).name, began)
            pictures = self._pictures(conversation)
            if pictures:
                newest = pictures[-1].read_bytes()
                Path(into).write_bytes(newest)
                made += len(pictures)
            self._forget(conversation)
            if outcome == "cancelled":
                raise GeminiError("Stopped.", "stopped", made)
            if outcome == "timeout":
                raise GeminiError(f"Gemini took longer than {MAKE_TIMEOUT} s, and was stopped.", "timeout", made)
            if pictures:
                return made, _sniff(newest) or "image/jpeg"
            if _SPENT.search(said):
                raise GeminiError("Gemini's allowance is used up for now" + (f": {said[:200]}" if said else "."), "limit", made)
            if not _BUSY.search(said):
                kind = "signed-out" if _OUT.search(said) and not reply.get("conversation_id") else "failed"
                raise GeminiError(SIGNED_OUT if kind == "signed-out" else
                                  "Gemini made no picture" + (f": {said[:300]}" if said else f" (exit code {code})."), kind, made)
            if attempt < ATTEMPTS - 1 and cancel.wait(WAIT):
                raise GeminiError("Stopped.", "stopped", made)
        if not _BUSY.search(said):
            raise GeminiError(f"Gemini took longer than {MAKE_TIMEOUT} s, and was stopped.", "timeout", made)
        raise GeminiError("Gemini is busy: Google has no room for its image model just now (tried "
                          f"{tried} {'time' if tried == 1 else 'times'}).", "busy", made)

    @staticmethod
    def _found(holder, since):
        """The conversation of a run that never said its id (stopped, or out of time), so that a picture it made is
        counted and its folder deleted: the folder begun since the run started whose log starts with the request and
        names the run's own empty folder, `holder` (agy writes it there once it hands the drawing on). "" for none."""
        brain = HOME / "brain"
        try:
            begun = [p for p in brain.iterdir() if p.is_dir() and p.stat().st_mtime >= since - 2]
        except OSError:
            return ""
        for folder in begun:
            try:
                with open(folder / ".system_generated" / "logs" / "transcript.jsonl", encoding="utf-8", errors="replace") as fh:
                    first = fh.readline()
                    rest = fh.read(2_000_000)
            except OSError:
                continue
            if '"USER_INPUT"' in first and holder in first + rest:
                return folder.name
        return ""

    @staticmethod
    def _pictures(conversation):
        """The pictures a run made, oldest first: in its own folder, never the copies under .system_generated."""
        folder = HOME / "brain" / conversation
        if not _CONVERSATION.fullmatch(conversation) or not folder.is_dir():
            return []
        return sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in PICTURES),
                      key=lambda p: (p.stat().st_mtime, p.name))

    @staticmethod
    def _forget(conversation):
        """That run's own folder in agy's brain, deleted once its picture is out: only that one."""
        folder = HOME / "brain" / conversation
        if _CONVERSATION.fullmatch(conversation) and folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)


# ---- side by side: the owner's rule for every picture ----

class _Pick:
    """Two pictures waiting for the owner's pick: each the file the studio made of it, ready to show and keep."""

    def __init__(self, owner, files, words, kind):
        self.id = secrets.token_urlsafe(9)
        self.owner, self.files, self.words, self.kind = owner, dict(files), words, kind
        self.chosen = None
        self.done = threading.Event()


_picks = {}
_picks_lock = threading.Lock()
_held = {"total": 0.0, "since": None}   # the clock of the time spent waiting for picks: it runs only while one waits


def held():
    """Seconds spent so far waiting for the owner's picks, all told. A run's time limit leaves them out (its runner
    takes held() as it starts and again as it checks the limit), so waiting for the owner never runs a request out of
    time."""
    with _picks_lock:
        since = _held["since"]
        return _held["total"] + (time.monotonic() - since if since is not None else 0.0)


def pick(owner, files, words="", kind="picture", cancel=None):
    """Shows the owner two pictures side by side (waiting() lists them under `owner`, a studio's run) and waits for their
    pick (choose()) however long it takes, never choosing for them (the owner's word, 4 Dec 2026: a
    timer had picked while they were busy), or until `cancel`: "chatgpt" or "gemini", or None when stopped."""
    one = _Pick(owner, files, words, kind)
    with _picks_lock:
        if _held["since"] is None:
            _held["since"] = time.monotonic()
        _picks[one.id] = one
    try:
        while not one.done.wait(0.2):
            if cancel is not None and cancel.is_set():
                break
        return one.chosen
    finally:
        with _picks_lock:
            _picks.pop(one.id, None)
            if _held["since"] is not None and not any(not p.done.is_set() for p in _picks.values()):
                _held["total"] += time.monotonic() - _held["since"]
                _held["since"] = None


def waiting(owner):
    """The picks waiting under `owner`, as its page shows them: [{"id", "words", "kind" (picture or art), "choices"
    (["chatgpt", "gemini"]), "names"}]."""
    with _picks_lock:
        found = [one for one in _picks.values() if one.owner == owner and not one.done.is_set()]
    return [{"id": one.id, "words": one.words, "kind": one.kind,
             "choices": [name for name in NAMES if name in one.files], "names": NAMES} for one in found]


def choose(pick_id, by):
    """The owner's pick: None when it was taken, else why not."""
    with _picks_lock:
        one = _picks.get(pick_id) if isinstance(pick_id, str) else None
        if one is None or one.done.is_set():
            return "That pick is over: the picture was chosen already, or the request was stopped."
        if by not in one.files:
            return "Pick ChatGPT's or Gemini's."
        one.chosen = by
        one.done.set()
    return None


def picture(pick_id, by):
    """The file of one picture of a pick still waiting, for the studio's page to show (None when there is none)."""
    with _picks_lock:
        one = _picks.get(pick_id) if isinstance(pick_id, str) else None
        path = one.files.get(by) if one is not None and isinstance(by, str) else None
    return Path(path) if path is not None and Path(path).is_file() else None


def side_by_side(chatgpt, gemini, owner=None, words="", kind="picture", cancel=None):
    """One picture, as the owner's rule says. `chatgpt` and `gemini` are each (why it can't draw now, "" when it can;
    draw(), which draws one and returns the file the studio made of it, or raises with why not, in words). Both able:
    both draw at once and the owner picks one (pick(), under `owner`), waited for however long it takes;
    with no `owner` to show a pick to, ChatGPT draws, and Gemini when ChatGPT can't. One able, or one failing: the
    other's, alone. Returns (who drew it, "chatgpt" or "gemini"; its file; what became of the other, in a sentence, or "").
    Raises PictureError, with each one's reason, when neither drew one."""
    cancel = cancel or threading.Event()
    asked = {"chatgpt": chatgpt, "gemini": gemini}
    able = {name: draw for name, (why, draw) in asked.items() if not why}
    why_not = {name: why for name, (why, _) in asked.items() if why}

    def neither():
        return PictureError("No picture: " + " ".join(f"{NAMES[n]}: {why_not.get(n) or 'no picture.'}".rstrip()
                                                      for n in NAMES))

    def other_said(by):
        other = "gemini" if by == "chatgpt" else "chatgpt"
        return f"{NAMES[other]} drew none ({why_not[other]})" if other in why_not else ""

    if not able:
        raise neither()
    if owner is None or len(able) == 1:
        for name in [n for n in NAMES if n in able]:   # ChatGPT first; Gemini when ChatGPT can't, or drew none
            try:
                return name, able[name](), other_said(name)
            except Exception as exc:  # noqa: BLE001 - its own words, said beside the other's
                why_not[name] = " ".join(str(exc).split()) or type(exc).__name__
            if cancel.is_set():
                raise PictureError("No picture: Stopped.")
        raise neither()
    made = {}

    def draw(name):
        try:
            made[name] = able[name]()
        except Exception as exc:  # noqa: BLE001
            why_not[name] = " ".join(str(exc).split()) or type(exc).__name__

    both = [threading.Thread(target=draw, args=(name,), name=f"picture-{name}", daemon=True) for name in able]
    for one in both:
        one.start()
    for one in both:
        one.join()
    if cancel.is_set():
        raise PictureError("No picture: Stopped.")
    if len(made) == 2:
        chosen = pick(owner, made, words, kind, cancel)
        if cancel.is_set():
            raise PictureError("No picture: Stopped.")
        if chosen:
            other = "gemini" if chosen == "chatgpt" else "chatgpt"
            return chosen, made[chosen], f"The owner picked {NAMES[chosen]}'s over {NAMES[other]}'s."
        raise PictureError("No picture: Stopped.")
    if made:
        by = next(iter(made))
        return by, made[by], other_said(by)
    raise neither()
