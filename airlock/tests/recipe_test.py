"""Recipes: the format, the exposure search, record and replay through the airlock, and taps.

The first part needs nothing extra: it checks the format and runs the search on the fake instrument's
real image numbers. The second part replays recipes through the airlock, which reads the screen with OCR
(brew install tesseract) and asks a Nod daemon with a simulated key (aiohttp: this Python, host/.venv,
or NOD_DAEMON_PYTHON)."""
import atexit
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOME = tempfile.mkdtemp()
os.environ["NOD_HOME"] = HOME                      # before nod.config loads
sys.path[:0] = [REPO, os.path.join(REPO, "host")]
from airlock import console, profile, protocol, recipe, rules, service, snapshot  # noqa: E402
from airlock.drivers import SimDriver  # noqa: E402
from airlock.sim.fake_imagelab import FakeImageLab  # noqa: E402
from nod import client, eventlog  # noqa: E402

P = profile.load("imagelab_sim")
R = rules.load("imagelab_sim")
GEL = os.path.join(REPO, "recipes", "gel_uv_sim.yaml")
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""), flush=True)


def write(text):
    path = os.path.join(tempfile.mkdtemp(), "r.yaml")
    with open(path, "w") as f:
        f.write(text)
    return path


def load_error(steps, head="name: t\nprofile: imagelab_sim\nrules: imagelab_sim\n"):
    try:
        recipe.load(write(head + "steps:\n" + steps))
        return None
    except recipe.RecipeError as e:
        return str(e)


# ================================================================ format (no OCR)
gel = recipe.load(GEL)
check("recipes/gel_uv_sim.yaml loads: UV filter, adjust exposure, Acquire, Save",
      [recipe.step_text(s) for s in gel.steps] == [
          "set Filter to UV Trans",
          "adjust Exposure (s) from 0.1 to 5 until saturated below 0.0001, mean 0.09 to 0.15 (at most 8 tries)",
          "click Acquire", "click Save", "set File name to gel_uv.png", "click OK", 'wait up to 5 s for "Saved gel_uv.png"'],
      str([recipe.step_text(s) for s in gel.steps]))
check("an unknown step is refused", "exactly one of" in (load_error("  - delete: gel_0001.png\n") or ""))
check("a step with two commands is refused", "exactly one of" in (load_error("  - {click: Preview, key: Enter}\n") or ""))
check("a recipe can't turn a tap off", "doesn't take" in (load_error("  - {click: Acquire, tap: false}\n") or "")
      and "unknown key" in (load_error("  - click: Acquire\n", "name: t\nprofile: imagelab_sim\nrules: imagelab_sim\n"
                                                                 "taps: false\n") or ""))
check("adjust bounds outside the rules' range are refused before anything runs",
      "outside the rules' range" in (load_error("  - adjust: Exposure (s)\n    between: [0.05, 8]\n"
                                                "    until: {saturated: {below: 0.01}}\n") or ""))
check("adjust needs a number field and real checks",
      "isn't a number field" in (load_error("  - {adjust: Filter, between: [1, 2], until: {mean: {above: 0.1}}}\n") or "")
      and "can't check" in (load_error("  - {adjust: Gain, between: [1, 2], until: {contrast: {above: 0.1}}}\n") or "")
      and "tries" in (load_error("  - {adjust: Gain, between: [1, 2], until: {mean: {above: 0.1}}, tries: 0}\n") or ""))
check("unknown names and unquoted Yes are caught", "no button" in (load_error("  - click: Acquier\n") or "")
      and "quotes" in (load_error("  - {set: File name, value: Yes}\n") or ""))
check("a command the airlock would refuse is caught when loading", "key can't type" in (load_error("  - key: '9'\n") or ""))
cmds = [protocol.command("set", "Filter", "UV Trans"), protocol.command("set", "Exposure (s)", "1.40"),
        protocol.command("set", "File name", "Yes"), protocol.command("click", "No"), protocol.command("key", value="Escape"),
        protocol.command("wait_for", value="Saved x.png", timeout_s=5.0), protocol.command("request_screenshot")]
text = recipe.dump("t", "imagelab_sim", "imagelab_sim", cmds, "a note\nsecond line")
again = recipe.load(write(text))
check("a recorded recipe reads back as the same commands (values like 1.40 and Yes stay text)",
      [protocol.parse(c) for c in again.steps] == [protocol.parse(c) for c in cmds] and text.startswith("# a note\n"), text)

# ================================================================ the search, on the fake's real image numbers (no OCR)
IA = P.find("image_panel").info["image_at"]


def measure_at(gain, log=None):
    def m(x):
        a = FakeImageLab(tempfile.mkdtemp())
        a.values.update(exposure=x, gain=gain)
        a._capture("preview")
        if log is not None:
            log.append(x)
        return snapshot.image_numbers(a.frame(), IA, (255, 0, 0))
    return m


adj = next(s for s in gel.steps if isinstance(s, recipe.Adjust))
quiet = lambda *a: None  # noqa: E731
for gain in (1.0, 2.0):
    for start in (0.1, 0.5, 1.0, 2.5, 5.0):
        tried = []
        try:
            v, tries = recipe.search(adj, measure_at(gain, tried), start, 3, quiet)
            good = recipe.judge(adj.checks, measure_at(gain)(v))[0] == 0
        except recipe.Stop as e:
            v, tries, good = str(e), [], False
        check(f"search reaches a good image from {start} s at gain {gain:g}", good and 0.1 <= v <= 5 and len(tried) <= 8
              and all(0.1 <= x <= 5 for x in tried), f"{v} after {tried}")


def stops(a, gain, start):
    try:
        recipe.search(a, measure_at(gain), start, 3, quiet)
        return None
    except recipe.Stop as e:
        return str(e)


narrow = recipe.Adjust("Exposure (s)", 0.1, 0.5, adj.checks, 8)
s = stops(narrow, 1.0, 0.3)
check("bounds too low to reach a bright enough image: stops at the upper bound", s and "upper bound 0.5" in s, s)
s = stops(recipe.Adjust("Exposure (s)", 0.3, 5, adj.checks, 8), 8.0, 1.0)
check("gain so high that the lowest exposure still saturates: stops at the lower bound", s and "lower bound 0.3" in s, s)
both = [recipe.Check("saturated", hi=0.0001), recipe.Check("mean", 0.2, 0.3)]
s = stops(recipe.Adjust("Exposure (s)", 0.1, 5, both, 8), 8.0, 1.0)
check("checks that pull opposite ways (saturated yet too dark): stops and says so", s and "can fix this" in s
      and "higher for mean" in s and "lower for saturated" in s, s)
s = stops(recipe.Adjust("Exposure (s)", 0.1, 5, adj.checks, 2), 1.0, 0.1)
check("out of tries: stops and says so", s and "in 2 tries" in s, s)

# ================================================================ replay (OCR and a daemon)
try:
    snapshot._tess()
except snapshot.OcrUnavailable as e:
    check("Tesseract is installed (needed for the rest)", False, str(e))
    print(f"\n{sum(results)}/{len(results)} passed")
    sys.exit(1)


def daemon_python():
    if os.environ.get("NOD_DAEMON_PYTHON"):
        return os.environ["NOD_DAEMON_PYTHON"]
    if importlib.util.find_spec("aiohttp"):
        return sys.executable
    return os.path.join(REPO, "host", ".venv", "bin", "python")


PORT = 47871
with open(os.path.join(HOME, "config.json"), "w") as f:
    json.dump({"port": PORT, "ask_ttl": 4}, f)
ENV = dict(os.environ, NOD_HOME=HOME, PYTHONPATH=os.path.join(REPO, "host"))


class Key:
    """A person at the bench: answers each request on the simulated key, after checking that nothing
    happened while it was waiting. answer: "tap", "double", or a list used in order."""

    def __init__(self, answer="tap", files=None):
        self.answer, self.files, self.seen, self.stop = answer, files, [], False
        self.waited_ok = True
        self.t = threading.Thread(target=self.run, daemon=True)
        self.t.start()

    def run(self):
        done = set()
        while not self.stop:
            try:
                pend = client.status()["pending"]
            except Exception:  # noqa: BLE001
                pend = []
            for p in pend:
                if p["id"] in done:
                    continue
                done.add(p["id"])
                before = self.files() if self.files else None
                time.sleep(0.5)                      # the airlock must be waiting, not running
                if self.files and self.files() != before:
                    self.waited_ok = False
                a = self.answer.pop(0) if isinstance(self.answer, list) else self.answer
                self.seen.append((p["l1"], p["source"], a))
                client.sim_press(0, a)
            time.sleep(0.1)

    def end(self):
        self.stop = True
        self.t.join(5)
        return self.seen


def replay(path, drv=None, answer="tap"):
    drv = drv or SimDriver(out_dir=tempfile.mkdtemp())
    svc = service.Service(drv, P, R)
    key = Key(answer, lambda: drv.app.state()["files"])
    out = io.StringIO()
    rep = recipe.replay(recipe.load(path), svc, lambda *a: print(*a, file=out))
    return rep, drv, key.end(), key.waited_ok, out.getvalue()


# ---------------------------------------------------------------- no daemon: the first gated step stops it
rep, drv, seen, _, text = replay(GEL)
check("with no daemon the recipe stops at Acquire and nothing is taken or saved",
      not rep.ok and rep.done == 2 and "step 3 of 7 (click Acquire)" in rep.message and "isn't reachable" in rep.message
      and drv.app.state()["files"] == [], rep.message)

daemon = subprocess.Popen([daemon_python(), "-m", "nod.cli", "daemon", "--sim", "1"], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, env=ENV)
atexit.register(daemon.terminate)
assert "nod daemon" in daemon.stdout.readline()

# ---------------------------------------------------------------- a good image from several starts
GATED = [("click Acquire", "airlock", "tap"), ("click Save", "airlock", "tap"), ("click OK", "airlock", "tap")]
for start in ("0.1", "3.0", "5.0"):
    drv = SimDriver(out_dir=tempfile.mkdtemp())
    drv.app.values["exposure"] = float(start)
    drv.app.texts["exposure"] = f"{float(start):.3f}"
    rep, drv, seen, waited, text = replay(GEL, drv)
    files = drv.app.state()["files"]
    clip = 0
    if "gel_uv.png" in files:
        from PIL import Image
        with Image.open(os.path.join(drv.app.out_dir, "gel_uv.png")) as im:
            clip = im.histogram()[255] / (im.size[0] * im.size[1])
    check(f"from {start} s: the recipe finds an exposure, Acquires and Saves gel_uv.png", rep.ok and rep.done == 7
          and files == ["gel_0001.png", "gel_uv.png"] and clip < 0.0001 and 0.1 <= drv.app.values["exposure"] <= 5,
          f"{rep.message} files {files} clipped {clip}\n{text}")
    check(f"from {start} s: Acquire, Save and OK each waited for their own tap", seen == GATED and waited, str(seen))
check("replay prints each step and each try", "1/7 set Filter to UV Trans" in text and "try 1: Exposure (s)" in text
      and "3/7 click Acquire" in text and "Done: all 7 steps" in text, text)

# ---------------------------------------------------------------- stops cleanly
narrow = open(GEL).read().replace("between: [0.1, 5]", "between: [0.1, 0.5]")
rep, drv, seen, _, text = replay(write(narrow))
check("bounds that can't fix the image: stops at the adjust step with the reason, and never asks for Acquire",
      not rep.ok and rep.done == 1 and "Stopped at step 2 of 7" in rep.message and "upper bound 0.5" in rep.message
      and "Nothing after it ran" in rep.message and seen == [] and drv.app.state()["files"] == [], rep.message)
drv = SimDriver(out_dir=tempfile.mkdtemp())
rep1 = replay(GEL, drv)[0]
first = open(os.path.join(drv.app.out_dir, "gel_uv.png"), "rb").read()
rep, drv, seen, _, text = replay(GEL, drv)
check("replaying into a folder that already has gel_uv.png stops at the replace question, file unchanged",
      rep1.ok and not rep.ok and rep.done == 6 and "Confirm Save As" in rep.message
      and open(os.path.join(drv.app.out_dir, "gel_uv.png"), "rb").read() == first, rep.message)

# ---------------------------------------------------------------- never skips a tap
rep, drv, seen, _, text = replay(GEL, answer=["tap", "double"])
check("a double tap on Save stops the recipe there: no dialog, no file",
      not rep.ok and rep.done == 3 and "step 4 of 7 (click Save)" in rep.message and "denied" in rep.message
      and drv.app.state()["files"] == ["gel_0001.png"] and drv.app.screen == "main" and len(seen) == 2, rep.message)
rep, drv, seen, _, text = replay(GEL, answer=["tap", "tap", "double"])
check("a double tap on OK: nothing is saved", not rep.ok and "step 6 of 7 (click OK)" in rep.message
      and drv.app.state()["files"] == ["gel_0001.png"], rep.message)
check("typing the file name in the Save dialog doesn't save by itself (Enter there would press OK)",
      drv.app.screen == "save_dialog" and drv.app.save_name == "gel_uv.png")

# ---------------------------------------------------------------- record, then replay the recording
work = tempfile.mkdtemp()
os.chdir(work)
inst = tempfile.mkdtemp()
key = Key("tap")
out = io.StringIO()
code = console.run(out=inst, record="mine", stdout=out,
                   stdin=io.StringIO("set filter White\nset exp 9\nset exp 1.2\nclick Preview\nclick Acquire\nfrobnicate\nquit\n"))
key.end()
mine = recipe.load(os.path.join(work, "recipes", "mine.yaml"))
check("record saves the commands that ran, not the refused ones", code == 0 and [recipe.step_text(s) for s in mine.steps] == [
    "set Filter to White", "set Exposure (s) to 1.2", "click Preview", "click Acquire"], out.getvalue()[-800:])
check("the recording explains how to edit it", "adjust: Exposure (s)" in open(os.path.join(work, "recipes", "mine.yaml")).read())
out = io.StringIO()
check("record won't replace a recipe unless told to",
      console.run(record="mine", stdout=out, stdin=io.StringIO("quit\n")) == 2 and "--force" in out.getvalue())
rep, drv, seen, _, _ = replay(os.path.join(work, "recipes", "mine.yaml"))
check("the recording replays", rep.ok and drv.app.filter == "White" and drv.app.values["exposure"] == 1.2
      and drv.app.state()["files"] == ["gel_0001.png"] and seen == [("click Acquire", "airlock", "tap")], rep.message)

# ---------------------------------------------------------------- the CLI, and the log
key = Key("tap")
r = subprocess.run([sys.executable, "-m", "nod.cli", "airlock", "replay", GEL, "--sim", "--out", tempfile.mkdtemp()],
                   capture_output=True, text=True, env=ENV)
key.end()
check("nod airlock replay recipes/gel_uv_sim.yaml --sim runs it", r.returncode == 0 and "Done: all 7 steps" in r.stdout,
      r.stdout[-1500:] + r.stderr[-500:])
bad = write(narrow)
r = subprocess.run([sys.executable, "-m", "nod.cli", "airlock", "replay", bad, "--sim"], capture_output=True, text=True, env=ENV)
check("when it stops, the CLI exits 1 with the reason", r.returncode == 1 and "Stopped at step 2 of 7" in r.stdout, r.stdout[-800:])
ev = [e for e in eventlog.read("airlock") if e["kind"] == "recipe"]
check("replays are logged: started, finished or stopped, with the file's hash",
      any("gel_uv_sim started (gel_uv_sim.yaml, sha256 " in e["summary"] for e in ev)
      and any(e["summary"].startswith("replay gel_uv_sim finished") for e in ev)
      and any("stopped at step 2" in e["summary"] and e["decision"] == "block" for e in ev))
check("the log's hash chain checks out", eventlog.verify() == (True, None), str(eventlog.verify()))

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
