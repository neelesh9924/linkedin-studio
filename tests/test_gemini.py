"""app/gemini.py, the shared module (the same file in Website Studio and LinkedIn Studio), through the stand-in agy
(tests/fake_agy.py, the same file in both too): agy found where it is named, on PATH or where it installs; no key or
credential in its environment; its sign-in and the plan's allowance read; one picture drawn, taken from its run's own
folder, which is then deleted (and only that one); a busy model tried again and then said; a spent allowance, no sign-in
and no program said plainly; Stop and the time limit; a flat ground asked for in place of a clear one; the sign-in's
window; and the owner's rule, side by side: both draw at once and the owner picks, ChatGPT's when no pick comes, the
other alone when one can't.

agy's home is a folder of each test's own (gemini.HOME and FAKE_AGY_HOME): no test runs the real agy or reads ~/.gemini."""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # the studio's own folder

from app import gemini  # noqa: E402
from app.gemini import Gemini, GeminiError, PictureError  # noqa: E402

FAKE_AGY = [sys.executable, str(Path(__file__).resolve().with_name("fake_agy.py"))]
BRIEF = "A brass tumbler of filter coffee in its saucer, warm morning light, painted in gouache."
SECRETS = {"GEMINI_API_KEY": "not-a-real-key", "GOOGLE_API_KEY": "not-a-real-key",
           "GOOGLE_APPLICATION_CREDENTIALS": "C:\\nowhere\\key.json", "AGY_ACCOUNT": "someone-else",
           "OPENAI_API_KEY": "not-a-real-key", "STUDIO_TEST_SECRET": "x"}


class GeminiCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gemini-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = self.tmp / "agy-home"
        (self.home / "brain").mkdir(parents=True)
        (self.home / "signed-in").write_text("yes", encoding="utf-8")
        self.log = self.tmp / "agy.jsonl"
        self.said = []
        for patch in (mock.patch.object(gemini, "HOME", self.home), mock.patch.object(gemini, "WAIT", 0.3),
                      mock.patch.object(gemini, "SHOW", gemini.NO_WINDOW),
                      mock.patch.dict(os.environ, {"FAKE_AGY_HOME": str(self.home), "FAKE_AGY_LOG": str(self.log),
                                                   **SECRETS})):
            patch.start()
            self.addCleanup(patch.stop)
        self.agy = Gemini(prefix=FAKE_AGY, log=self.said.append)
        self.into = self.tmp / "picture.jpg"

    def env(self, **values):
        patch = mock.patch.dict(os.environ, {f"FAKE_AGY_{k.upper()}": str(v) for k, v in values.items()})
        patch.start()
        self.addCleanup(patch.stop)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()] if self.log.exists() else []

    def drawings(self):
        return [c for c in self.calls() if c["argv"][:1] == ["-p"]]


class FindTest(GeminiCase):
    def test_found_where_the_settings_name_it_else_on_path_else_where_it_installs(self):
        name = "agy.exe" if os.name == "nt" else "agy"
        named = self.tmp / "tools" / name
        named.parent.mkdir()
        named.write_bytes(b"MZ")
        self.assertEqual(gemini.find(str(named)), str(named))
        self.assertEqual(gemini.find(f'"{named}"'), str(named), "a path copied with its quotes")
        self.assertEqual(gemini.find(str(self.tmp / "nowhere" / name)), "", "named but not there: not found")
        shim = self.tmp / "tools" / "agy.cmd"
        shim.write_text("@echo off", encoding="utf-8")
        self.assertEqual(gemini.find(str(shim)), "", "a .cmd would have cmd.exe read the prompt")
        on_path = self.tmp / "path"
        on_path.mkdir()
        shutil.copy(named, on_path / name)
        local = self.tmp / "local"
        with mock.patch.dict(os.environ, {"PATH": str(on_path), "LOCALAPPDATA": str(local)}):
            self.assertEqual(Path(gemini.find("")), on_path / name)
            os.environ["PATH"] = str(self.tmp / "empty")
            self.assertEqual(gemini.find(""), "", "not on PATH and not installed")
            (local / "agy" / "bin").mkdir(parents=True)
            shutil.copy(named, local / "agy" / "bin" / name)
            self.assertEqual(Path(gemini.find("")), local / "agy" / "bin" / name, "where its installer puts it")

    def test_no_key_or_credential_reaches_agy(self):
        env = gemini.environment()
        for name in SECRETS:
            self.assertNotIn(name, env)
        self.assertIn("PATH", env)
        self.assertEqual(env["FAKE_AGY_HOME"], str(self.home))
        self.agy.usage()
        self.agy.make(BRIEF, self.into)
        self.assertTrue(self.calls())
        for call in self.calls():
            self.assertEqual(call["secrets"], [], call["argv"][:1])


class SignInTest(GeminiCase):
    def test_signed_in_and_what_is_left_of_the_allowance(self):
        self.env(left="0.4,0.75")
        state = self.agy.usage()
        self.assertIs(state["signed_in"], True)
        self.assertEqual([(lim["window"], lim["left"]) for lim in state["limits"]], [("weekly", 0.75), ("5h", 0.4)])
        self.assertEqual(self.agy.ready(), "")
        card = self.agy.check()
        self.assertTrue(card["ok"] and card["signedIn"] and card["found"])
        self.assertEqual(card["limits"][1]["name"], "Five Hour Limit Remaining")
        self.assertRegex(card["limits"][1]["renews"], r"^Thu 3 Dec, \d{1,2}:\d\d [ap]m$")
        self.assertEqual([c["argv"] for c in self.calls()], [["usage", "--json"]] * 2)

    def test_signed_out_said_plainly_and_nothing_drawn(self):
        (self.home / "signed-in").unlink()
        self.assertEqual(self.agy.ready(), "", "nothing known yet: make() reads it first")
        state = self.agy.usage()
        self.assertIs(state["signed_in"], False)
        self.assertEqual(state["error"], gemini.SIGNED_OUT)
        self.assertEqual(self.agy.ready(), gemini.SIGNED_OUT)
        card = self.agy.check()
        self.assertFalse(card["ok"] or card["signedIn"])
        self.assertIn("Sign in", card["error"])
        with self.assertRaises(GeminiError) as caught:
            self.agy.make(BRIEF, self.into)
        self.assertEqual(caught.exception.kind, "signed-out")
        self.assertEqual(self.drawings(), [], "no picture asked of no sign-in")

    def test_an_allowance_used_up_is_said_with_when_it_renews(self):
        self.env(left="0,0.5")
        self.agy.usage()
        self.assertRegex(self.agy.ready(), r"^Gemini's five hour limit is used up until Thu 3 Dec, \d{1,2}:\d\d [ap]m\.$")
        self.assertFalse(self.agy.check()["ok"])
        with self.assertRaises(GeminiError) as caught:
            self.agy.make(BRIEF, self.into)
        self.assertEqual(caught.exception.kind, "limit")
        self.assertEqual(self.drawings(), [], "no picture asked of a spent plan")

    def test_not_on_this_pc(self):
        nowhere = Gemini(program=lambda: str(self.tmp / "nowhere" / "agy.exe"))
        self.assertIsNone(nowhere.command()[0])
        self.assertEqual(nowhere.ready(), gemini.MISSING)
        card = nowhere.check()
        self.assertFalse(card["found"] or card["ok"])
        self.assertIn("not found where the settings say", card["error"])
        with self.assertRaises(GeminiError) as caught:
            nowhere.make(BRIEF, self.into)
        self.assertEqual(caught.exception.kind, "missing")
        self.assertEqual(self.calls(), [])

    def test_the_sign_in_window_then_who_is_signed_in(self):
        (self.home / "signed-in").unlink()
        ended = threading.Event()
        self.assertIsNone(self.agy.sign_in(done=ended.set))
        self.assertEqual(self.agy.login["state"], "waiting")
        self.assertIn("already open", self.agy.sign_in())
        self.assertTrue(ended.wait(20))
        self.assertEqual(self.agy.login["state"], "done")
        self.assertEqual(self.agy.ready(), "")
        sign_in = [c for c in self.calls() if not c["argv"]]
        self.assertEqual(len(sign_in), 1)
        self.assertEqual(sign_in[0]["cwd_held"], [], "agy opens in an empty folder of its own")
        self.assertEqual(sign_in[0]["secrets"], [])

    def test_stop_waiting_closes_the_window(self):
        (self.home / "signed-in").unlink()
        self.env(login="hang")
        ended = threading.Event()
        began = time.monotonic()
        self.assertIsNone(self.agy.sign_in(done=ended.set))
        time.sleep(0.5)
        self.agy.stop_sign_in()
        self.assertTrue(ended.wait(20))
        self.assertLess(time.monotonic() - began, 15, "its window was closed, not waited for")
        self.assertEqual(self.agy.login["state"], "idle")


class MakeTest(GeminiCase):
    def test_one_picture_from_its_run_s_own_folder_which_then_goes(self):
        other = self.home / "brain" / "0b1c2d3e-0000-4000-8000-000000000000"
        other.mkdir()
        (other / "someone_else.jpg").write_bytes(b"theirs")
        made, mime = self.agy.make(BRIEF, self.into, aspect="3:2")
        self.assertEqual((made, mime), (1, "image/jpeg"))
        self.assertTrue(self.into.read_bytes().endswith(b"v1"))
        self.assertTrue(self.into.read_bytes().startswith(b"\xff\xd8\xff"))
        drawing = self.drawings()[0]
        prompt = drawing["argv"][1]
        self.assertIn(gemini.ONCE, prompt)
        self.assertIn("Aspect ratio: 3:2.", prompt)
        self.assertTrue(prompt.endswith(BRIEF))
        for flag in (["--output-format", "json"], ["--mode", "accept-edits"], ["--sandbox"]):
            self.assertIn(" ".join(flag), " ".join(drawing["argv"]))
        self.assertRegex(" ".join(drawing["argv"]), r"--print-timeout \d+s$")
        self.assertEqual(drawing["cwd_held"], [], "it draws in an empty folder of its own")
        self.assertNotEqual(Path(drawing["cwd"]).resolve(), Path.cwd().resolve())
        self.assertFalse(Path(drawing["cwd"]).exists(), "and that folder is gone afterwards")
        left = sorted(p.name for p in (self.home / "brain").iterdir())
        self.assertEqual(len(left), 2, "its own folder deleted; another conversation's and its helper's left")
        self.assertIn(other.name, left)
        self.assertTrue((other / "someone_else.jpg").is_file())
        self.assertTrue(self.said and "agy -p" in self.said[0])

    def test_of_several_the_newest_never_a_copy(self):
        self.env(mode="three")
        made, _ = self.agy.make(BRIEF, self.into)
        self.assertEqual(made, 3, "every one it made is counted")
        self.assertTrue(self.into.read_bytes().endswith(b"v3"))

    def test_busy_is_tried_again_then_said(self):
        self.env(mode="busy")
        began = time.monotonic()
        with self.assertRaises(GeminiError) as caught:
            self.agy.make(BRIEF, self.into)
        self.assertEqual(caught.exception.kind, "busy")
        self.assertEqual(str(caught.exception),
                         "Gemini is busy: Google has no room for its image model just now (tried 3 times).")
        self.assertEqual(len(self.drawings()), gemini.ATTEMPTS)
        self.assertGreaterEqual(time.monotonic() - began, 2 * gemini.WAIT)
        self.assertEqual(len(list((self.home / "brain").iterdir())), gemini.ATTEMPTS,
                         "each try's own folder gone; only its helper's left")

    def test_busy_once_then_drawn(self):
        self.env(mode="busy-once")
        self.assertEqual(self.agy.make(BRIEF, self.into)[0], 1)
        self.assertEqual(len(self.drawings()), 2)

    def test_spent_signed_out_and_nothing_drawn_are_not_tried_again(self):
        for mode, kind, words in (("spent", "limit", "allowance is used up"), ("signed-out", "signed-out", "Sign in"),
                                  ("none", "failed", "Gemini made no picture")):
            with self.subTest(mode=mode):
                self.log.unlink(missing_ok=True)
                self.env(mode=mode)
                with self.assertRaises(GeminiError) as caught:
                    self.agy.make(BRIEF, self.into)
                self.assertEqual(caught.exception.kind, kind)
                self.assertIn(words, str(caught.exception))
                self.assertEqual(len(self.drawings()), 1)

    def test_stop_and_the_time_limit(self):
        self.env(mode="hang")
        stop = threading.Event()
        threading.Timer(1.5, stop.set).start()
        began = time.monotonic()
        with self.assertRaises(GeminiError) as caught:
            self.agy.make(BRIEF, self.into, cancel=stop)
        self.assertEqual(caught.exception.kind, "stopped")
        self.assertLess(time.monotonic() - began, 10)
        with mock.patch.object(gemini, "MAKE_TIMEOUT", 2):
            began = time.monotonic()
            with self.assertRaises(GeminiError) as caught:
                self.agy.make(BRIEF, self.into)
        self.assertEqual(caught.exception.kind, "timeout")
        self.assertLess(time.monotonic() - began, 10)

    def test_a_picture_made_before_a_stop_is_counted(self):
        self.env(mode="late")
        stop = threading.Event()
        threading.Timer(2.5, stop.set).start()
        with self.assertRaises(GeminiError) as caught:
            self.agy.make(BRIEF, self.into, cancel=stop)
        self.assertEqual((caught.exception.kind, caught.exception.made), ("stopped", 1))
        self.assertEqual(len(list((self.home / "brain").iterdir())), 1, "its folder gone all the same")

    def test_a_shape_it_does_not_draw_is_refused(self):
        with self.assertRaises(GeminiError):
            self.agy.make(BRIEF, self.into, aspect="7:3")
        self.assertEqual(self.calls(), [])


class GroundTest(unittest.TestCase):
    def test_a_flat_ground_in_place_of_a_clear_one(self):
        style = "A die-cut sticker, a white border all round, no text, on a fully transparent background, centred."
        brief = gemini.on_flat_ground(f"A brass tumbler of filter coffee. {style}")
        self.assertNotIn("transparent", brief)
        self.assertIn("perfectly flat, solid, uniform pure green (#00FF00) background", brief)
        self.assertIn("that colour nowhere in the subject", brief)
        self.assertIn("pure magenta (#FF00FF)", gemini.on_flat_ground(f"A bowl of avocado toast with mint. {style}"))
        self.assertIn("pure blue (#0000FF)", gemini.on_flat_ground(f"A green leaf on a pink plate. {style}"))
        plain = gemini.on_flat_ground("A paper boat on a desk")
        self.assertTrue(plain.startswith("A paper boat on a desk Draw it on a perfectly flat"))
        self.assertIn("keyOut", gemini.KEY_OUT)


class SideBySideTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gemini-side-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.times = {}

    def drawer(self, name, seconds=0.6, fails=""):
        def draw():
            began = time.monotonic()
            time.sleep(seconds)
            self.times[name] = (began, time.monotonic())
            if fails:
                raise RuntimeError(fails)
            path = self.tmp / f"{name}.webp"
            path.write_bytes(name.encode())
            return path
        return draw

    def answer(self, owner, by, after=0.0):
        """The owner, in the studio: waits for the pick to show, then picks."""
        seen = {}

        def owner_picks():
            for _ in range(200):
                shown = gemini.waiting(owner)
                if shown:
                    seen.update(shown[0])
                    seen["file"] = gemini.picture(shown[0]["id"], "gemini")
                    time.sleep(after)
                    seen["refused"] = gemini.choose(shown[0]["id"], by)
                    return
                time.sleep(0.05)

        thread = threading.Thread(target=owner_picks, daemon=True)
        thread.start()
        return seen, thread

    def test_both_draw_at_once_and_the_owner_picks(self):
        seen, thread = self.answer("run-1", "gemini")
        by, path, said = gemini.side_by_side(("", self.drawer("chatgpt")), ("", self.drawer("gemini")), owner="run-1",
                                             words="the top photo", kind="art")
        thread.join(5)
        self.assertEqual((by, path.read_bytes()), ("gemini", b"gemini"))
        self.assertEqual(said, "The owner picked Gemini's over ChatGPT's.")
        (c0, c1), (g0, g1) = self.times["chatgpt"], self.times["gemini"]
        self.assertTrue(c0 < g1 and g0 < c1, "the two drew at the same time")
        self.assertEqual(seen["choices"], ["chatgpt", "gemini"])
        self.assertEqual((seen["words"], seen["kind"], seen["names"]["gemini"]), ("the top photo", "art", "Gemini"))
        self.assertNotIn("left", seen, "no clock: the pick waits for the owner")
        self.assertEqual(seen["file"], self.tmp / "gemini.webp")
        self.assertIsNone(seen["refused"])
        self.assertEqual(gemini.waiting("run-1"), [], "nothing waits once picked")

    def test_the_pick_waits_for_the_owner_its_time_left_out_and_stop_ends_it(self):
        # the owner's word, 4 Dec 2026: no timer picks for them; the pick waits, and only Stop ends it
        cancel, out = threading.Event(), {}

        def run():
            try:
                out["got"] = gemini.side_by_side(("", self.drawer("chatgpt", 0.1)), ("", self.drawer("gemini", 0.1)),
                                                  owner="run-2", cancel=cancel)
            except PictureError as exc:
                out["error"] = str(exc)

        held_from = gemini.held()
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        for _ in range(100):
            if gemini.waiting("run-2"):
                break
            time.sleep(0.05)
        time.sleep(1.5)
        self.assertTrue(thread.is_alive(), "still waiting for the owner: nothing picked for them")
        self.assertEqual(len(gemini.waiting("run-2")), 1)
        self.assertGreater(gemini.held() - held_from, 1.0, "the wait is counted, to be left out of the run's limit")
        cancel.set()
        thread.join(5)
        self.assertEqual(out, {"error": "No picture: Stopped."})
        stopped_at = gemini.held()
        time.sleep(0.3)
        self.assertAlmostEqual(gemini.held(), stopped_at, places=2, msg="the clock stops once nothing waits")
        self.assertEqual(gemini.waiting("run-2"), [])

    def test_one_that_can_t_leaves_the_other_alone(self):
        gemini_drew = []
        by, path, said = gemini.side_by_side(("", self.drawer("chatgpt", 0.1)),
                                             ("Gemini is not signed in.", lambda: gemini_drew.append(1)), owner="run-3")
        self.assertEqual((by, said, gemini_drew), ("chatgpt", "Gemini drew none (Gemini is not signed in.)", []))
        by, path, said = gemini.side_by_side(("ChatGPT is not signed in.", None), ("", self.drawer("gemini", 0.1)),
                                             owner="run-3")
        self.assertEqual((by, path.read_bytes()), ("gemini", b"gemini"))

    def test_one_failing_leaves_the_other_s_and_both_failing_says_both(self):
        by, path, said = gemini.side_by_side(("", self.drawer("chatgpt", 0.1, fails="ChatGPT's limit is reached.")),
                                             ("", self.drawer("gemini", 0.2)), owner="run-4")
        self.assertEqual((by, said), ("gemini", "ChatGPT drew none (ChatGPT's limit is reached.)"))
        with self.assertRaises(PictureError) as caught:
            gemini.side_by_side(("", self.drawer("chatgpt", 0.1, fails="ChatGPT's limit is reached.")),
                                ("", self.drawer("gemini", 0.1, fails="Gemini is busy.")), owner="run-4")
        self.assertEqual(str(caught.exception), "No picture: ChatGPT: ChatGPT's limit is reached. Gemini: Gemini is busy.")
        with self.assertRaises(PictureError) as caught:
            gemini.side_by_side(("ChatGPT is not set up.", None), ("Gemini is not signed in.", None), owner="run-4")
        self.assertIn("ChatGPT is not set up.", str(caught.exception))

    def test_with_no_one_to_pick_only_one_draws(self):
        by, _, _ = gemini.side_by_side(("", self.drawer("chatgpt", 0.1)), ("", self.drawer("gemini", 0.1)))
        self.assertEqual((by, sorted(self.times)), ("chatgpt", ["chatgpt"]))
        by, _, said = gemini.side_by_side(("", self.drawer("chatgpt", 0.1, fails="ChatGPT is out of pictures.")),
                                          ("", self.drawer("gemini", 0.1)))
        self.assertEqual((by, said), ("gemini", "ChatGPT drew none (ChatGPT is out of pictures.)"))

    def test_a_pick_is_refused_once_over_or_for_no_one(self):
        self.assertIn("over", gemini.choose("no-such-pick", "gemini"))
        seen, thread = self.answer("run-5", "claude")
        out = {}
        runner = threading.Thread(target=lambda: out.update(by=gemini.side_by_side(
            ("", self.drawer("chatgpt", 0.1)), ("", self.drawer("gemini", 0.1)), owner="run-5")[0]), daemon=True)
        runner.start()
        thread.join(5)
        self.assertEqual(seen["refused"], "Pick ChatGPT's or Gemini's.")
        self.assertIsNone(gemini.choose(seen["id"], "chatgpt"), "still waiting after a refused pick: the owner picks")
        runner.join(5)
        self.assertEqual(out["by"], "chatgpt")
        self.assertIn("over", gemini.choose(seen["id"], "gemini"))
        self.assertIsNone(gemini.picture(seen["id"], "gemini"))

    def test_stop_while_the_owner_picks(self):
        stop = threading.Event()
        threading.Timer(1.0, stop.set).start()
        with self.assertRaises(PictureError) as caught:
            gemini.side_by_side(("", self.drawer("chatgpt", 0.1)), ("", self.drawer("gemini", 0.1)), owner="run-6",
                                cancel=stop)
        self.assertEqual(str(caught.exception), "No picture: Stopped.")


if __name__ == "__main__":
    unittest.main()
