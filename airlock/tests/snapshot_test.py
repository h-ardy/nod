"""Snapshots of the fake ImageLab: OCR reads every field correctly across many states, buttons and
dialogs are found, unreadable regions are marked instead of guessed, the image numbers move the right
way with exposure, and the message matches spec/formats.md. Needs Tesseract (brew install tesseract)."""
import json
import os
import random
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
from PIL import ImageDraw, ImageFilter  # noqa: E402

from airlock import profile, snapshot  # noqa: E402
from airlock.drivers import Driver, SimDriver  # noqa: E402

P = profile.load("imagelab_sim")
MAIN4 = ["Preview", "Acquire", "Save", "Export"]
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))


def new():
    return SimDriver(out_dir=tempfile.mkdtemp())


def do(drv, *steps):
    """Steps: a profile region name to click, ("type", text) or ("key", combo)."""
    for s in steps:
        if isinstance(s, tuple):
            getattr(drv, s[0])(s[1])
        else:
            drv.click(*P.find(s).center)
    return drv


def snap(drv_or_frame):
    frame = drv_or_frame.screenshot() if isinstance(drv_or_frame, Driver) else drv_or_frame
    return snapshot.snapshot(frame, P)


# ---------------------------------------------------------------- driver
try:
    Driver()
    check("Driver is an interface (can't be used directly)", False)
except TypeError:
    check("Driver is an interface (can't be used directly)", True)
d = new()
check("SimDriver screenshot is the 1280x800 screen", d.screenshot().size == (1280, 800))
do(d, "gain", ("type", "4\n"))
check("SimDriver click, type and key reach the instrument", d.app.values["gain"] == 4.0)

# ---------------------------------------------------------------- message format
t0 = time.time()
s = snap(new())
took = time.time() - t0
check("snapshot has exactly the spec's keys", list(s) == ["type", "v", "window", "fields", "buttons", "dialogs", "image",
                                                         "unreadable"], str(list(s)))
check("type is snapshot and v is 1", s["type"] == "snapshot" and s["v"] == 1)
check("it is plain JSON", json.loads(json.dumps(s)) == s)
check("window title is read from the title bar", s["window"] == "ImageLab 4.2 (simulated)", str(s["window"]))
check("fresh screen: no image yet, so image is null", s["image"] is None, str(s["image"]))
print(f"     (one snapshot took {took:.2f} s)")

# ---------------------------------------------------------------- OCR reads every field, in many states
STATES = []
for v in ("0.001", "0.250", "1.250", "2.000", "12.500", "30.000"):
    STATES.append((f"exposure {v}", ["exposure", ("type", v + "\n"), "preview"], None))
for v in ("1.5", "2.5", "8.0"):
    STATES.append((f"gain {v}", ["gain", ("type", v + "\n"), "preview"], None))
for f in ("white", "blue"):
    STATES.append((f"filter {f}", ["filter", f"filter.option.{f}"], None))
STATES += [
    ("field selected (white on blue)", ["exposure"], None),
    ("caret at the end of the field", ["exposure", "exposure"], None),
    ("typed but not committed yet", ["exposure", ("type", "2.4")], None),
    ("field emptied while editing", ["gain", ("key", "backspace")], None),
    ("filter list open", ["filter"], {"buttons": ["Preview", "Export", "UV Trans", "White", "Blue"]}),
    ("settings menu open (covers part of Exposure)", ["menu.settings"],
     {"buttons": MAIN4 + ["Calibration...", "Reset to defaults"], "hidden": ["exposure"]}),
    ("calibration dialog", ["menu.settings", "settings.calibration"],
     {"buttons": ["Preview", "Acquire", "Run dark frame", "Close"], "dialogs": ["Calibration"], "hidden": ["filter"]}),
    ("save dialog, name selected", ["acquire", "save"],
     {"buttons": ["Preview", "Acquire", "Save", "OK", "Cancel"], "dialogs": ["Save image as"], "name": True}),
    ("save dialog, typed name", ["acquire", "save", ("type", "run_01.png")],
     {"buttons": ["Preview", "Acquire", "Save", "OK", "Cancel"], "dialogs": ["Save image as"], "name": True}),
    ("replace question", ["acquire", "save", ("type", "gel_0001.png"), "save_dialog.ok"],
     {"buttons": ["Preview", "Acquire", "Save", "Yes", "No"], "dialogs": ["Save image as", "Confirm Save As"]}),
]
LABEL = {"exposure": "Exposure (s)", "gain": "Gain", "filter": "Filter"}
for name, steps, exp in STATES:
    exp = exp or {}
    drv = do(new(), *steps)
    app = drv.app
    want = {LABEL[k]: (app.filter if k == "filter" else app.texts[k]) for k in LABEL if k not in exp.get("hidden", [])}
    if exp.get("name"):
        want["File name"] = app.save_name
    s = snap(drv)
    ok = (s["fields"] == want and s["unreadable"] == [] and s["buttons"] == exp.get("buttons", MAIN4)
          and s["dialogs"] == exp.get("dialogs", []))
    check(f"reads the screen: {name}", ok,
          f"fields {s['fields']} want {want}; buttons {s['buttons']}; dialogs {s['dialogs']}; unreadable {s['unreadable']}")

# ---------------------------------------------------------------- unreadable, never guessed
rnd = random.Random(3)


def scribble(frame, box):
    d = ImageDraw.Draw(frame)
    for _ in range(60):
        x1, x2 = rnd.randint(box[0], box[2]), rnd.randint(box[0], box[2])
        y1, y2 = rnd.randint(box[1], box[3]), rnd.randint(box[1], box[3])
        d.line((x1, y1, x2, y2), fill=(rnd.randint(0, 120),) * 3, width=2)
    return frame


f = scribble(new().screenshot(), P.find("exposure").box)
s = snap(f)
check("a scribbled field is unreadable, not guessed", "Exposure (s)" in s["unreadable"] and "Exposure (s)" not in s["fields"]
      and s["fields"].get("Gain") == "1.0", str(s))
f = new().screenshot()
ImageDraw.Draw(f).rectangle((203, 203, 370, 227), fill=(255, 255, 255))
ImageDraw.Draw(f).text((206, 206), "Purple", fill=(0, 0, 0))
s = snap(f)
check("a dropdown showing something that isn't one of its options is unreadable", "Filter" in s["unreadable"]
      and "Filter" not in s["fields"], str(s))
f = scribble(new().screenshot(), (0, 0, 420, 30))
s = snap(f)
check("a scribbled title bar makes the window unreadable", s["window"] is None and "window" in s["unreadable"], str(s))

# ---------------------------------------------------------------- image numbers
series = []
for e in ("0.25", "0.5", "1.0", "1.5", "2.5", "4.0"):
    series.append((float(e), snap(do(new(), "exposure", ("type", e + "\n"), "preview"))["image"]))
means = [im["mean"] for _, im in series]
sats = [im["saturated"] for _, im in series]
sharp = [im["sharpness"] for _, im in series]
check("image numbers are all between 0 and 1", all(0 <= v <= 1 for _, im in series for v in im.values()), str(series))
check("mean brightness rises with exposure", means == sorted(means) and len(set(means)) == len(means), str(means))
check("nothing saturated up to 1.5 s", all(s == 0 for (e, _), s in zip(series, sats) if e <= 1.5), str(sats))
check("saturation appears above 2 s and grows", 0 < sats[4] < sats[5], str(sats))
check("sharpness stays about the same as exposure changes", max(sharp) - min(sharp) < 0.15, str(sharp))
check("mean rises with gain too", snap(do(new(), "gain", ("type", "3\n"), "preview"))["image"]["mean"] > series[1][1]["mean"])
drv = do(new(), "preview")
f = drv.screenshot()
ia = P.find("image_panel").info["image_at"]
f.paste(f.crop(ia).filter(ImageFilter.GaussianBlur(3)), ia[:2])
blurred, sharp_im = snap(f)["image"]["sharpness"], snap(drv)["image"]["sharpness"]
check("a blurred image scores lower sharpness", blurred < sharp_im - 0.05, f"{blurred} vs {sharp_im}")
check("image is null while a dialog covers the panel", snap(do(new(), "acquire", "save"))["image"] is None)

# ---------------------------------------------------------------- CLI
env = dict(os.environ, PYTHONPATH=os.path.join(REPO, "host"))
r = subprocess.run([sys.executable, "-m", "nod.cli", "airlock", "snapshot", "--sim", "--out", tempfile.mkdtemp()],
                   capture_output=True, text=True, env=env)
try:
    out = json.loads(r.stdout)
except json.JSONDecodeError:
    out = {}
check("nod airlock snapshot --sim prints the snapshot", r.returncode == 0 and out.get("type") == "snapshot"
      and out.get("fields") == {"Exposure (s)": "0.500", "Gain": "1.0", "Filter": "UV Trans"}, r.stdout + r.stderr)

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
