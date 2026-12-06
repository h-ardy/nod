"""Fake ImageLab: every control changes state, saturation behaves as described, the replace question
appears, and the screen profile matches where the controls really are."""
import os
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
from airlock import profile  # noqa: E402
from airlock.sim.fake_imagelab import FakeImageLab, render_gel  # noqa: E402

results = []
P = profile.load("imagelab_sim")


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))


def new():
    return FakeImageLab(tempfile.mkdtemp())


def at(app, name):
    """Click the center of a control, the way later airlock code will: from the profile."""
    app.click(*P.find(name).center)


def set_field(app, name, text):
    at(app, name)
    app.type(text)
    app.key("enter")


def gel_px(app, x, y):
    """Pixel of the gel as drawn on screen (x, y inside the gel)."""
    ix = P.find("image_panel").info["image_at"]
    return app.frame().getpixel((ix[0] + x, ix[1] + y))


# ---------------------------------------------------------------- profile matches the program
app = new()
check("frame is 1280x800 RGB", app.frame().size == (P.width, P.height) == (1280, 800) and app.frame().mode == "RGB")
check("title bar is drawn where the profile says", app.frame().getpixel((5, 15))[2] > 90, str(app.frame().getpixel((5, 15))))
setup = {"main": [], "filter_open": ["filter"], "settings_menu": ["menu.settings"],
         "calibration": ["menu.settings", "settings.calibration"], "save_dialog": ["preview", "save"],
         "confirm": ["acquire", "save", "@type:gel_0001.png", "save_dialog.ok"]}
for screen, steps in setup.items():
    app = new()
    for s in steps:
        app.type(s[6:]) if s.startswith("@type:") else at(app, s)
    bad = [(n, app.control_at(*r.center)) for n, r in P.screen(screen).items() if app.control_at(*r.center) != n]
    check(f"profile screen '{screen}': the center of every box is that control", app.screen == screen and not bad,
          f"screen {app.screen}, mismatches {bad}")

# ---------------------------------------------------------------- fields
app = new()
at(app, "exposure")
check("clicking a field focuses it and selects all of it", app.state()["focus"] == "exposure" and app.select_all)
app.type("1.25")
check("typing replaces the selected text", app.state()["texts"]["exposure"] == "1.25" and app.values["exposure"] == 0.5)
app.key("enter")
check("enter commits Exposure", app.values["exposure"] == 1.25 and app.state()["texts"]["exposure"] == "1.250"
      and "Exposure (s) set to 1.250 s" in app.status, app.status)
app.key("tab")
app.type("3")
app.key("tab")
check("tab commits Gain and moves between the two fields", app.values["gain"] == 3.0 and app.focus == "exposure")
set_field(app, "gain", "abc")
check("a non-number is refused and the old value kept", app.values["gain"] == 3.0 and "must be a number" in app.status, app.status)
set_field(app, "exposure", "45")
check("an out-of-range value is refused", app.values["exposure"] == 1.25 and "0.001 to 30.000" in app.status, app.status)
at(app, "exposure")
at(app, "exposure")
app.key("backspace")
app.type("9")
app.key("enter")
check("second click puts the caret at the end; backspace deletes one", app.values["exposure"] == 1.259, app.texts["exposure"])
at(app, "gain")
app.type("2")
at(app, "preview")
check("clicking a button commits the field you were typing in first", app.values["gain"] == 2.0 and "gain 2.0" in app.status, app.status)
at(app, "exposure")
app.type("7")
app.key("escape")
check("escape cancels an edit", app.values["exposure"] == 1.259 and app.texts["exposure"] == "1.259" and app.focus is None)

# ---------------------------------------------------------------- filter dropdown
app = new()
at(app, "filter")
check("clicking Filter opens its list", app.screen == "filter_open")
at(app, "filter.option.blue")
check("clicking an option picks it and closes the list", app.filter == "Blue" and app.screen == "main")
at(app, "filter")
app.key("down")
app.key("down")
app.key("enter")
check("up/down and enter pick from the open list", app.filter == "White", app.filter)
at(app, "filter")
at(app, "preview")
check("a click outside the open list only closes it", app.screen == "main" and app.image is None and app.filter == "White")

# ---------------------------------------------------------------- preview, acquire, export
app = new()
before = app.frame()
at(app, "preview")
check("Preview shows an image and saves nothing", app.image_kind == "preview" and app.state()["files"] == []
      and app.frame().tobytes() != before.tobytes())
at(app, "acquire")
at(app, "acquire")
files = app.state()["files"]
check("Acquire writes gel_0001.png, then gel_0002.png", files == ["gel_0001.png", "gel_0002.png"], str(files))
from PIL import Image  # noqa: E402
with Image.open(os.path.join(app.out_dir, "gel_0001.png")) as im:
    check("acquired file is an 8-bit grayscale 560x600 PNG", im.format == "PNG" and im.mode == "L" and im.size == (560, 600))
at(app, "export")
check("Export writes export_0001.tif", "export_0001.tif" in app.state()["files"])
app2 = new()
at(app2, "save")
at(app2, "export")
check("Save and Export with no image say so and do nothing",
      app2.screen == "main" and app2.state()["files"] == [] and "Nothing to export" in app2.status, app2.status)

# ---------------------------------------------------------------- brightness and saturation
maxes = [render_gel(e, 1.0).getextrema()[1] for e in (0.25, 0.5, 1.0, 1.5)]
check("brightness grows with exposure", maxes == sorted(set(maxes)), str(maxes))
check("brightness grows with gain", render_gel(0.5, 1.0).getextrema()[1] < render_gel(0.5, 2.0).getextrema()[1]
      < render_gel(0.5, 4.0).getextrema()[1])
check("no saturation at 1.8 s, gain 1.0", render_gel(1.8, 1.0).histogram()[255] == 0)
check("bands saturate at 2.2 s, gain 1.0", render_gel(2.2, 1.0).histogram()[255] > 0)
first = next(e / 100 for e in range(150, 300) if render_gel(e / 100, 1.0).histogram()[255])
check("saturation starts at about 2.0 s at default gain", 1.95 <= first <= 2.1, str(first))
check("gain 2.0 saturates at 1.2 s", render_gel(1.2, 2.0).histogram()[255] > 0)
check("the Blue filter is dimmer", render_gel(1.0, 1.0, "Blue").getextrema()[1] < render_gel(1.0, 1.0).getextrema()[1])
check("the White filter shows dark bands on a bright background",
      render_gel(0.5, 1.0, "White").getpixel((10, 590)) > render_gel(0.5, 1.0, "White").getpixel((318, 300)))
app = new()
set_field(app, "exposure", "2.4")
at(app, "preview")
check("on screen: saturated pixels show red and the status warns", gel_px(app, 318, 300) == (255, 0, 0)
      and "saturated pixels" in app.status and app.state()["saturated_px"] > 0, f"{gel_px(app, 318, 300)} {app.status}")

# ---------------------------------------------------------------- Save and the replace question
app = new()
at(app, "acquire")
at(app, "save")
check("Save opens the Save dialog with the name selected", app.screen == "save_dialog" and app.focus == "save_dialog.name"
      and app.select_all)
app.type("run1")
app.key("enter")
check("Save writes the name, adding .png", "run1.png" in app.state()["files"] and app.screen == "main", app.status)
first_bytes = open(os.path.join(app.out_dir, "run1.png"), "rb").read()
set_field(app, "exposure", "1.5")
at(app, "acquire")
at(app, "save")
app.type("run1.png")
at(app, "save_dialog.ok")
check("saving over an existing file shows the confirm dialog", app.screen == "confirm"
      and app.pending_save == "run1.png", app.screen)
app.type("zzz")
check("typing while the question is open changes nothing", app.save_name == "run1.png")
at(app, "preview")
check("clicks outside the dialog do nothing", app.screen == "confirm" and app.image_kind == "acquired")
app.key("enter")
check("enter answers No (the default): back to Save, file unchanged", app.screen == "save_dialog"
      and open(os.path.join(app.out_dir, "run1.png"), "rb").read() == first_bytes, app.screen)
at(app, "save_dialog.ok")
at(app, "confirm.no")
check("No keeps the file", open(os.path.join(app.out_dir, "run1.png"), "rb").read() == first_bytes)
at(app, "save_dialog.ok")
at(app, "confirm.yes")
check("Yes replaces the file and closes both dialogs", app.screen == "main" and app.status == "Saved run1.png."
      and open(os.path.join(app.out_dir, "run1.png"), "rb").read() != first_bytes, app.status)
at(app, "save")
app.type("a/b")
app.key("enter")
check("a bad file name is refused", app.screen == "save_dialog" and "can't" in app.status, app.status)
at(app, "save_dialog.cancel")
check("Cancel closes the Save dialog", app.screen == "main" and app.status == "Save cancelled.")

# ---------------------------------------------------------------- Settings menu and Calibration
app = new()
at(app, "menu.settings")
check("Settings opens its menu", app.screen == "settings_menu")
at(app, "settings.calibration")
check("Calibration... opens the Calibration screen", app.screen == "calibration")
at(app, "preview")
check("the main window doesn't respond while Calibration is open", app.image is None)
at(app, "calibration.flat_field")
check("the checkbox turns flat-field off", app.flat_field is False)
at(app, "calibration.dark_frame")
check("Run dark frame records a time", app.dark_frame is not None and "Dark frame done" in app.status)
at(app, "calibration.close")
check("Close returns to the main window", app.screen == "main")
edge_off = render_gel(1.0, 1.0, flat_field=False).getpixel((58, 500))
edge_on = render_gel(1.0, 1.0, flat_field=True).getpixel((58, 500))
check("without flat-field the corners are dimmer", edge_off < edge_on, f"{edge_off} {edge_on}")
check("a dark frame removes the background offset",
      render_gel(1.0, 1.0, dark_frame=True).getpixel((5, 5)) < render_gel(1.0, 1.0).getpixel((5, 5)))
set_field(app, "exposure", "3")
at(app, "filter")
at(app, "filter.option.white")
at(app, "menu.settings")
at(app, "settings.reset")
check("Reset to defaults restores exposure, gain, filter and flat-field",
      (app.values["exposure"], app.values["gain"], app.filter, app.flat_field) == (0.5, 1.0, "UV Trans", True))
at(app, "menu.file")
check("disabled menus do nothing", app.screen == "main")
at(app, "exposure")
at(app, "exposure")
was = app.select_all
app.key("ctrl+a")
check("ctrl+a selects all of the focused field", was is False and app.select_all)

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
