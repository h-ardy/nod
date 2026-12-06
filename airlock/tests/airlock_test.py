"""The airlock against the fake ImageLab: commands, rules, taps on a simulated key, checks after each
command, and the event log. The first part needs nothing extra. The second part reads the screen with
OCR (brew install tesseract) and runs a Nod daemon with a simulated key, so it needs aiohttp too: this
Python, or host/.venv, or NOD_DAEMON_PYTHON."""
import atexit
import dataclasses
import importlib.util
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
from PIL import Image, ImageDraw  # noqa: E402

from airlock import console, profile, protocol, rules, service, snapshot  # noqa: E402
from airlock.drivers import SimDriver  # noqa: E402
from airlock.sim.fake_imagelab import _font  # noqa: E402
from nod import eventlog  # noqa: E402

P = profile.load("imagelab_sim")
R = rules.load("imagelab_sim")
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""), flush=True)


def C(do, target=None, value=None, **kw):
    return protocol.command(do, target, value, **kw)


def refused(raw):
    try:
        protocol.parse(raw)
        return None
    except protocol.Refused as e:
        return str(e)


# ================================================================ protocol (no OCR)
for bad in ("delete", "type", "drag", "run_macro", "", None):
    r = refused({"type": "command", "v": 1, "do": bad, "target": "x"})
    check(f"unknown command {bad!r} is refused", r and "unknown command" in r, r)
check("a command needs type command", "type must be" in (refused({"type": "snapshot", "v": 1, "do": "click"}) or ""))
check("a command needs v 1", "version" in (refused({"type": "command", "do": "click", "target": "Preview"}) or "")
      and "version" in (refused({"type": "command", "v": 2, "do": "click", "target": "Preview"}) or ""))
check("extra fields are refused", "unexpected" in (refused(dict(C("click", "Preview"), shell="rm -rf /")) or ""))
check("set needs a target and a value", refused(C("set", "Exposure (s)")) and refused(C("set", value="1")))
check("click needs a target, and key doesn't take one", refused(C("click")) and refused(C("key", "Preview", "Enter")))
check("key can't type text, so a range can't be stepped around",
      "use set" in (refused(C("key", value="9")) or "") and refused(C("key", value="shift+a"))
      and refused(C("key", value="hello")) and not refused(C("key", value="ctrl+a")) and not refused(C("key", value="Enter")))
check("wait_for timeout must be 0 to 120 s", refused(C("wait_for", value="x", timeout_s=500))
      and refused(C("wait_for", value="x", timeout_s=True)) and protocol.parse(C("wait_for", value="x"))["timeout_s"] == 10)
check("text that isn't JSON is refused", "not JSON" in (refused("click Preview") or ""))
check("a JSON text command parses", protocol.parse(json.dumps(C("click", "Preview")))["target"] == "Preview")
check("result message has the spec's keys", list(protocol.result(True, True)) == ["type", "v", "ok", "verified", "reason"]
      and protocol.result(False, reason="x")["v"] == 1)

# ================================================================ rules (no OCR)
check("rules file loads and fits the profile", rules.check_profile(R, P) == [] and R.ranges == {"Exposure (s)": (0.1, 5.0)})


def bad_rules(text):
    path = os.path.join(tempfile.mkdtemp(), "r.yaml")
    open(path, "w").write("instrument: x\nprofile: imagelab_sim\nwindow: x\n" + text)
    try:
        rules.load(path=path)
        return None
    except rules.RulesError as e:
        return str(e)


check("unquoted Yes in a rules file is caught", "quotes" in (bad_rules("ask:\n  - {name: a, do: click, target: Yes}\n") or ""))
check("a rule with no conditions is refused", "no conditions" in (bad_rules("allow:\n  - {name: all}\n") or ""))
check("a misspelled condition is refused", "unknown key" in (bad_rules("block:\n  - {name: b, targit: Save}\n") or ""))
MAIN = {"type": "snapshot", "v": 1, "window": "ImageLab 4.2 (simulated)", "fields": {"Exposure (s)": "0.500", "Gain": "1.0",
        "Filter": "UV Trans"}, "buttons": ["Preview", "Acquire", "Save", "Export"], "dialogs": [], "image": None, "unreadable": []}


def dec(cmd, snap=MAIN):
    d = rules.check(R, protocol.parse(cmd), snap, P)
    return d.action, d.rule


check("range ends are allowed", dec(C("set", "Exposure (s)", "0.1")) == dec(C("set", "Exposure (s)", "5")) == ("allow", "set-exposure"))
check("out-of-range or odd exposure values are blocked",
      all(dec(C("set", "Exposure (s)", v))[0] == "block" for v in ("0.09", "5.01", "6", "-1", "1e1", "nan", "inf", "1,5", "abc")))
check("Acquire, Save and Export ask; Preview is allowed", [dec(C("click", t)) for t in ("Acquire", "Save", "Export", "Preview")]
      == [("ask", "acquire"), ("ask", "save"), ("ask", "export"), ("allow", "preview")])
check("anything no rule names asks", dec(C("click", "Settings")) == ("ask", "otherwise") and dec(C("set", "Gain", "2"))[0] == "ask")
check("the Calibration menu item is blocked", dec(C("click", "Calibration...")) == ("block", "calibration"))
calib = dict(MAIN, dialogs=["Calibration"], buttons=["Preview", "Acquire", "Run dark frame", "Close"])
check("while Calibration is open, everything is blocked",
      all(dec(c, calib) == ("block", "calibration") for c in (C("set", "Exposure (s)", "1"), C("click", "Close"),
                                                              C("key", value="Escape"), C("request_screenshot"))))
check("another window, or an unreadable title, blocks everything",
      dec(C("click", "Preview"), dict(MAIN, window="Terminal")) == ("block", "other-window")
      and dec(C("wait_for", value="x"), dict(MAIN, window=None)) == ("block", "other-window"))

# ================================================================ console parsing (no OCR)
pl = lambda s: console.parse_line(s, P)  # noqa: E731
check("console: set exp 1.4 means Exposure (s)", pl("set exp 1.4") == C("set", "Exposure (s)", "1.4"))
check("console: option names with spaces", pl("set filter UV Trans") == C("set", "Filter", "UV Trans"))
check("console: click acq, key, wait_for with a timeout, screenshot",
      pl("click acq") == C("click", "Acquire") and pl("key Escape") == C("key", value="Escape")
      and pl('wait_for "Saved run1.png" 5') == C("wait_for", value="Saved run1.png", timeout_s=5.0)
      and pl("screenshot") == C("request_screenshot"))
check("console: unknown words go through, for the airlock to refuse", pl("delete gel_0001.png")["do"] == "delete")

# ================================================================ with OCR and a daemon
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


HPY = daemon_python()
PORT = 47861
with open(os.path.join(HOME, "config.json"), "w") as f:
    json.dump({"port": PORT, "ask_ttl": 3}, f)
ENV = dict(os.environ, NOD_HOME=HOME, PYTHONPATH=os.path.join(REPO, "host"))


def nod(*args):
    return subprocess.run([HPY, "-m", "nod.cli", *args], env=ENV, capture_output=True, text=True)


def new(drv=None, rules_=R, prof=P):
    drv = drv or SimDriver(out_dir=tempfile.mkdtemp())
    return service.Service(drv, prof, rules_), drv


def run_bg(svc, msg):
    box = {}
    t = threading.Thread(target=lambda: box.update(out=svc.handle(msg)))
    t.start()
    return t, box


def pending(timeout=15):
    t0 = time.time()
    while time.time() - t0 < timeout:
        p = json.loads(nod("status").stdout or "{}").get("pending")
        if p:
            return p
        time.sleep(0.1)
    return []


def ok_verified(out):
    return out.message == {"type": "result", "v": 1, "ok": True, "verified": True, "reason": None}


# ---------------------------------------------------------------- no daemon yet
svc, drv = new()
t0 = time.time()
out = svc.handle(C("click", "Acquire"))
check("with no daemon, a command that needs a tap is refused, not run", not out.message["ok"]
      and "isn't reachable" in out.message["reason"] and drv.app.state()["files"] == [] and time.time() - t0 < 20,
      out.message["reason"])

daemon = subprocess.Popen([HPY, "-m", "nod.cli", "daemon", "--sim", "1"], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, env=ENV)
atexit.register(daemon.terminate)
first = daemon.stdout.readline()
assert "nod daemon" in first, first

# ---------------------------------------------------------------- allowed commands run and are checked
svc, drv = new()
out = svc.handle(C("set", "Exposure (s)", "1.4"))
check("set Exposure 1.4 runs and the new snapshot confirms it", ok_verified(out) and drv.app.values["exposure"] == 1.4,
      str(out.message))
out = svc.handle(C("set", "Filter", "White"))
check("set Filter White picks it from the list and is confirmed", ok_verified(out) and drv.app.filter == "White", str(out.message))
out = svc.handle(C("click", "Preview"))
check("click Preview runs and the screen changed", ok_verified(out) and drv.app.image_kind == "preview", str(out.message))
out = svc.handle(C("wait_for", value="Preview", timeout_s=2))
check("wait_for finds text on screen", ok_verified(out), str(out.message))
out = svc.handle(C("wait_for", value="Saved run99.png", timeout_s=1))
check("wait_for gives up after its timeout", not out.message["ok"] and "didn't appear" in out.message["reason"], str(out.message))

# ---------------------------------------------------------------- out of range
before = drv.app.state()
for v in ("6", "0.05", "abc"):
    out = svc.handle(C("set", "Exposure (s)", v))
    check(f"set Exposure {v} is refused by the range rule", not out.message["ok"] and "range Exposure (s)" in out.message["reason"]
          and "0.1 to 5" in out.message["reason"], str(out.message))
check("nothing was typed or clicked for the refused values", drv.app.state() == before)

# ---------------------------------------------------------------- calibration
svc, drv = new()
drv.click(*P.find("menu.settings").center)             # a person opened the Settings menu at the bench
out = svc.handle(C("click", "Calibration..."))
check("click Calibration... is blocked", not out.message["ok"] and "rule 'calibration'" in out.message["reason"]
      and drv.app.screen == "settings_menu", str(out.message))
drv.click(*P.find("settings.calibration").center)      # and opened Calibration by hand
for c in (C("click", "Run dark frame"), C("click", "Close"), C("set", "Exposure (s)", "1"), C("key", value="Escape")):
    out = svc.handle(c)
    check(f"while Calibration is open, {protocol.describe(protocol.parse(c))} is blocked",
          not out.message["ok"] and "Calibration dialog is open" in out.message["reason"], str(out.message))
check("Calibration is untouched", drv.app.screen == "calibration" and drv.app.dark_frame is None and drv.app.values["exposure"] == 0.5)

# ---------------------------------------------------------------- Acquire waits for a tap
svc, drv = new()
t, box = run_bg(svc, C("click", "Acquire"))
p = pending()
check("Acquire waits for a tap: the request is on the key, from the airlock", p and p[0]["source"] == "airlock"
      and p[0]["l1"] == "click Acquire", str(p))
check("nothing is written before the tap", drv.app.state()["files"] == [] and t.is_alive())
dot = subprocess.run([HPY, "-c", (
    "import asyncio, json, aiohttp, sys\n"
    "async def m():\n"
    "    async with aiohttp.ClientSession() as s:\n"
    f"        async with s.ws_connect('http://127.0.0.1:{PORT}/v1/events?token=' + open(sys.argv[1]).read().strip()) as ws:\n"
    "            print(json.dumps(await ws.receive_json()))\n"
    "asyncio.run(m())\n"), os.path.join(HOME, "token")], capture_output=True, text=True)
try:
    hello = json.loads(dot.stdout)
    req = hello["pending"][0]
except (json.JSONDecodeError, KeyError, IndexError):
    req = {}
check("Nod Dot gets it like any other request, labeled AIRLOCK with the details",
      req.get("label") == "AIRLOCK" and req.get("l1") == "click Acquire" and "Rule: acquire" in req.get("detail", "")
      and "Exposure (s) 0.500" in req.get("detail", ""), dot.stdout + dot.stderr)
nod("press", "0", "tap")
t.join(30)
check("after a tap, Acquire runs and is confirmed", "out" in box and ok_verified(box["out"])
      and drv.app.state()["files"] == ["gel_0001.png"], str(box.get("out") and box["out"].message))

t, box = run_bg(svc, C("click", "Acquire"))
pending()
nod("press", "0", "double")
t.join(30)
check("a double tap denies it and nothing runs", not box["out"].message["ok"] and "denied" in box["out"].message["reason"]
      and drv.app.state()["files"] == ["gel_0001.png"], str(box["out"].message))
out = svc.handle(C("click", "Acquire"))
check("no answer in time refuses it", not out.message["ok"] and "in time" in out.message["reason"]
      and drv.app.state()["files"] == ["gel_0001.png"], str(out.message))

# ---------------------------------------------------------------- request_screenshot
# The instrument window sits at (100, 80) on a bigger screen next to another program, the way HDMI
# capture will see it. The approved screenshot must be only the instrument window.
OX, OY = 100, 80


class Desktop(SimDriver):
    cover_title = False

    def screenshot(self):
        screen = Image.new("RGB", (1600, 1000), (40, 90, 60))
        d = ImageDraw.Draw(screen)
        d.rectangle((1420, 100, 1590, 400), fill=(250, 250, 250))
        d.text((1430, 110), "Lab notes: do not share", fill=(0, 0, 0), font=_font(14))
        screen.paste(super().screenshot(), (OX, OY))
        if self.cover_title:                          # another program's window on top of the title bar
            d.rectangle((OX - 20, OY - 10, OX + 600, OY + 40), fill=(236, 236, 236))
            d.text((OX + 10, OY + 4), "Terminal", fill=(0, 0, 0), font=_font(16))
        return screen

    def click(self, x, y):
        super().click(x - OX, y - OY)


PD = dataclasses.replace(P, origin=(OX, OY))
allow_shot = rules.load("imagelab_sim")
allow_shot.lists["ask"] = [r for r in allow_shot.lists["ask"] if r.name != "screenshot"]
allow_shot.lists["allow"].append(rules.Rule("screenshot-ok", "allow", do=("request_screenshot",)))
svc, drv = new(Desktop(out_dir=tempfile.mkdtemp()), allow_shot, PD)
out = svc.handle(C("set", "Exposure (s)", "2"))
check("on a bigger screen, set still finds the field (clicks are offset by the window)", ok_verified(out)
      and drv.app.values["exposure"] == 2.0, str(out.message))
t, box = run_bg(svc, C("request_screenshot"))
p = pending()
check("request_screenshot asks for a tap even when the rules would allow it", p and p[0]["l1"].startswith("screenshot")
      and t.is_alive(), str(p))
nod("press", "0", "tap")
t.join(30)
img = box["out"].image
check("the approved screenshot is cropped to the instrument window", ok_verified(box["out"]) and img is not None
      and img.size == (1280, 800) and img.tobytes() == drv.app.frame().tobytes(), str(box["out"].message))
drv.cover_title = True
out = svc.handle(C("click", "Preview"))
check("another program's window over the instrument blocks commands", not out.message["ok"]
      and "rule 'other-window'" in out.message["reason"] and drv.app.image_kind is None, str(out.message))

# ---------------------------------------------------------------- a set that doesn't take


class DropsLastKey(SimDriver):
    """A keyboard link that loses the last key of what it types."""

    def type(self, text):
        super().type(text[:-1])


svc, drv = new(DropsLastKey(out_dir=tempfile.mkdtemp()))
out = svc.handle(C("set", "Exposure (s)", "1.4"))
check("a failed set is caught by the check afterwards", out.message["ok"] is False and out.message["verified"] is False
      and "shows 1.000 after setting 1.4" in out.message["reason"], str(out.message))

# ---------------------------------------------------------------- unknown commands
svc, drv = new()
before = drv.app.state()
for raw in ({"type": "command", "v": 1, "do": "delete", "target": "gel_0001.png"},
            {"type": "command", "v": 1, "do": "type", "value": "9"}, "not json", [1, 2]):
    out = svc.handle(raw)
    check(f"unknown command {json.dumps(raw)[:50]} is refused", out.message["ok"] is False
          and out.message["reason"].startswith("refused:"), str(out.message))
check("unknown commands touch nothing", drv.app.state() == before)

# ---------------------------------------------------------------- the event log
ev = eventlog.read("airlock")
check("every airlock line is marked source airlock and has the spec's fields",
      ev and all(e["source"] == "airlock" and list(e) == list(eventlog.FIELDS) for e in ev))
tapped = next((e["session"] for e in ev if e["kind"] == "answer" and e["rule"] == "acquire" and e["answered_by"] == "key"), None)
acq = [(e["kind"], e["decision"], e["answered_by"]) for e in ev if e["session"] == tapped and e["rule"] == "acquire"]
check("Acquire is logged as command (ask), answer (tap), result", acq[:3] == [("command", "ask", None), ("answer", "allow", "key"),
                                                                             ("result", "allow", None)], str(acq))
check("the denied and unanswered ones are logged as blocked", acq[3:] == [
    ("command", "ask", None), ("answer", "block", "key"), ("result", "block", None),
    ("command", "ask", None), ("answer", "block", None), ("result", "block", None)], str(acq))
check("blocked and refused commands are logged with their rule",
      any(e["kind"] == "command" and e["decision"] == "block" and e["rule"] == "calibration" for e in ev)
      and any(e["rule"] == "protocol" and e["tool"] == "delete" for e in ev)
      and any(e["rule"] == "range Exposure (s)" for e in ev))
check("the log's hash chain checks out", eventlog.verify() == (True, None), str(eventlog.verify()))

# ---------------------------------------------------------------- nod airlock run --sim
r = subprocess.run([sys.executable, "-m", "nod.cli", "airlock", "run", "--sim", "--out", tempfile.mkdtemp()],
                   input="set exp 1.2\nclick Calibration...\nfrobnicate\nquit\n", capture_output=True, text=True, env=ENV)
res = [json.loads(x[3:]) for x in r.stdout.split("airlock> ") for x in x.splitlines() if x.startswith("<- ")]
check("nod airlock run --sim takes typed commands and prints each result",
      r.returncode == 0 and len(res) == 3 and res[0]["ok"] and res[0]["verified"] and "calibration" in res[1]["reason"]
      and "unknown command" in res[2]["reason"], r.stdout[-1500:] + r.stderr[-500:])

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
