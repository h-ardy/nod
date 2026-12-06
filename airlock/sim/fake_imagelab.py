"""A fake of an old gel-imager program, "ImageLab 4.2 (simulated)", to develop the Nod airlock against.

It draws 1280x800 frames with Pillow and takes input the way a real screen does:
click(x, y), type(text) and key(combo). Nothing here talks to real hardware, and the gel is made up.

How the picture behaves:
  brightness grows with exposure x gain. With the default UV Trans filter at gain 1.0 the brightest
  band clips (saturates) a little above 2.0 s. Saturated pixels show red, like real imagers do.
  The Blue filter is dimmer. The White filter shows dark bands on a bright background, which washes
  out quickly. Flat-field correction (on by default, in Settings > Calibration) evens out the corners.
  Until a dark frame is run, the background carries a small offset.

Files: Acquire writes gel_0001.png, gel_0002.png ... into the output folder. Save asks for a name and
asks again before replacing a file. Export writes export_0001.tif ...
"""
import random
import re
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

TITLE = "ImageLab 4.2 (simulated)"
W, H = 1280, 800
GEL_W, GEL_H = 560, 600
FILTERS = ["UV Trans", "White", "Blue"]
FILTER_KEYS = {"UV Trans": "uv_trans", "White": "white", "Blue": "blue"}

# ------------------------------------------------------------------ layout (profiles/imagelab_sim.yaml describes the same boxes)
# box = (x1, y1, x2, y2); x2 and y2 are outside the box
MAIN = {
    "title_bar": (0, 0, 1280, 30),
    "menu.file": (8, 30, 58, 54),
    "menu.settings": (62, 30, 142, 54),
    "menu.help": (146, 30, 196, 54),
    "exposure": (200, 100, 360, 130),
    "gain": (200, 150, 360, 180),
    "filter": (200, 200, 400, 230),
    "preview": (40, 270, 150, 310),
    "acquire": (165, 270, 275, 310),
    "save": (290, 270, 400, 310),
    "export": (415, 270, 525, 310),
    "image_info": (24, 350, 620, 560),
    "image_panel": (640, 70, 1260, 740),
    "status_line": (0, 772, 1280, 800),
}
FILTER_OPEN = {f"filter.option.{FILTER_KEYS[f]}": (200, 230 + 30 * i, 400, 260 + 30 * i) for i, f in enumerate(FILTERS)}
SETTINGS_MENU = {
    "settings.calibration": (62, 54, 262, 84),
    "settings.reset": (62, 84, 262, 114),
}
CALIBRATION = {
    "calibration.dialog": (390, 200, 890, 560),
    "calibration.flat_field": (420, 256, 700, 284),
    "calibration.dark_frame": (420, 320, 600, 360),
    "calibration.close": (770, 500, 870, 540),
}
SAVE_DIALOG = {
    "save_dialog.dialog": (440, 260, 840, 470),
    "save_dialog.name": (464, 320, 816, 350),
    "save_dialog.ok": (600, 410, 700, 446),
    "save_dialog.cancel": (716, 410, 816, 446),
}
CONFIRM = {
    "confirm.dialog": (470, 320, 810, 470),
    "confirm.yes": (540, 420, 640, 456),
    "confirm.no": (656, 420, 756, 456),
}
GEL_AT = (670, 105)            # top left of the gel inside the image panel

FIELDS = {
    "exposure": {"label": "Exposure (s)", "lo": 0.001, "hi": 30.0, "fmt": "{:.3f}", "default": 0.5, "unit": " s"},
    "gain": {"label": "Gain", "lo": 1.0, "hi": 8.0, "fmt": "{:.1f}", "default": 1.0, "unit": ""},
}

# colors: a gray late-90s desktop app
FACE, LIGHT, SHADOW, DARK = (212, 208, 200), (255, 255, 255), (128, 128, 128), (64, 64, 64)
TITLE_A, TITLE_B, SELECT, TEXT, GREY = (10, 36, 106), (166, 202, 240), (10, 36, 106), (0, 0, 0), (128, 128, 128)


def _font(size):
    return ImageFont.load_default(size=size)


F12, F14, F16 = _font(12), _font(14), _font(16)


def _inside(box, x, y):
    return box[0] <= x < box[2] and box[1] <= y < box[3]


# ------------------------------------------------------------------ the made-up gel
# (lane, y, strength 0..1). Lane 0 is a ladder. The one 1.0 band sits near the middle of the gel.
BANDS = [(0, y, s) for y, s in zip((90, 130, 165, 200, 240, 290, 350, 420, 500),
                                   (0.35, 0.40, 0.45, 0.50, 0.85, 0.50, 0.45, 0.40, 0.35))] + [
    (1, 180, 0.55), (1, 330, 0.30),
    (2, 210, 0.70), (2, 260, 0.25), (2, 450, 0.40),
    (3, 150, 0.45), (3, 380, 0.60),
    (4, 300, 1.00), (4, 470, 0.20),
    (5, 240, 0.65), (5, 410, 0.50),
    (6, 120, 0.30), (6, 330, 0.75),
    (7, 280, 0.15),
]
_cache = {}


def _lane_x(i):
    return 30 + i * 66


def strength_map():
    """Where the DNA is, 0..255 for strength 0..1. Built once."""
    if "map" not in _cache:
        m = Image.new("L", (GEL_W, GEL_H), 0)
        d = ImageDraw.Draw(m)
        for i in range(8):
            x = _lane_x(i)
            d.rectangle((x, 24, x + 47, 33), fill=40)                  # well
            d.rectangle((x + 4, 34, x + 43, 560), fill=8 + 3 * (i % 3))  # faint smear down the lane
        for lane, y, s in BANDS:
            x = _lane_x(lane)
            d.rectangle((x + 1, y - 5, x + 46, y + 5), fill=round(255 * s))
        m = m.filter(ImageFilter.GaussianBlur(1.5))
        rnd = random.Random(7)                                          # same grain every run
        tile = Image.new("L", (128, 128))
        tile.putdata([max(0, min(255, round(rnd.gauss(128, 2)))) for _ in range(128 * 128)])
        noise = Image.new("L", (GEL_W, GEL_H))
        for ty in range(0, GEL_H, 128):
            for tx in range(0, GEL_W, 128):
                noise.paste(tile, (tx, ty))
        _cache["map"] = ImageChops.add(m, noise, scale=1.0, offset=-128)
    return _cache["map"]


def vignette():
    """Uneven illumination: corners about 18 percent dimmer. Flat-field correction removes it."""
    if "vig" not in _cache:
        small = Image.new("L", (56, 60))
        cx, cy, rmax = 27.5, 29.5, (27.5 ** 2 + 29.5 ** 2) ** 0.5
        small.putdata([round(255 * (1 - 0.18 * (((x - cx) ** 2 + (y - cy) ** 2) ** 0.5 / rmax) ** 2))
                       for y in range(60) for x in range(56)])
        _cache["vig"] = small.resize((GEL_W, GEL_H), Image.BILINEAR)
    return _cache["vig"]


def render_gel(exposure, gain, filt="UV Trans", flat_field=True, dark_frame=False):
    """The 8-bit grayscale picture the camera would give for these settings."""
    m = strength_map()
    if not flat_field:
        m = ImageChops.multiply(m, vignette())
    eg = exposure * gain
    bias = 0 if dark_frame else 10
    if filt == "White":
        lut = [255 * eg * 0.9 * (1 - 0.75 * v / 255) + bias for v in range(256)]
    else:
        k = 0.55 if filt == "Blue" else 1.0
        lut = [120 * eg * k * (0.04 + 0.96 * v / 255) + bias for v in range(256)]
    return m.point([max(0, min(255, round(v))) for v in lut])


# ------------------------------------------------------------------ the program
class FakeImageLab:
    def __init__(self, out_dir=None):
        self.out_dir = Path(out_dir or Path(tempfile.gettempdir()) / "imagelab-sim")
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.values = {k: f["default"] for k, f in FIELDS.items()}
        self.texts = {k: f["fmt"].format(f["default"]) for k, f in FIELDS.items()}
        self.filter = "UV Trans"
        self.flat_field = True
        self.dark_frame = None              # time of the last dark frame, or None
        self.popup = None                   # "filter_open" | "settings_menu"
        self.popup_pick = 0                 # highlighted row in the open filter list
        self.modals = []                    # stack: "calibration" | "save_dialog" | "confirm"
        self.focus = None                   # "exposure" | "gain" | "save_dialog.name"
        self.select_all = False
        self.save_name = "untitled.png"
        self.pending_save = None            # file name waiting for the replace answer
        self.image = None                   # last picture (grayscale), from Preview or Acquire
        self.image_kind = None              # "preview" | "acquired"
        self.last_file = None
        self.status = "Ready."
        self._frame = None

    # ------------------------------------------------------------ what's on screen
    @property
    def screen(self):
        if self.modals:
            return self.modals[-1]
        return self.popup or "main"

    def layers(self):
        """The boxes that are live right now, top layer first. A modal dialog hides everything under it."""
        return {"main": [MAIN], "filter_open": [FILTER_OPEN, MAIN], "settings_menu": [SETTINGS_MENU, MAIN],
                "calibration": [CALIBRATION], "save_dialog": [SAVE_DIALOG], "confirm": [CONFIRM]}[self.screen]

    def control_at(self, x, y):
        """Name of the box under (x, y): the top layer wins, then the smallest box. None if nothing."""
        for layer in self.layers():
            hits = [(n, b) for n, b in layer.items() if _inside(b, x, y)]
            if hits:
                return min(hits, key=lambda nb: (nb[1][2] - nb[1][0]) * (nb[1][3] - nb[1][1]))[0]
        return None

    def saturated_px(self):
        return self.image.histogram()[255] if self.image else 0

    def state(self):
        """Ground truth for tests. The airlock itself should read the screen, not this."""
        return {"screen": self.screen, "exposure": self.values["exposure"], "gain": self.values["gain"],
                "filter": self.filter, "texts": dict(self.texts, **{"save_dialog.name": self.save_name}),
                "focus": self.focus, "select_all": self.select_all, "flat_field": self.flat_field,
                "dark_frame": self.dark_frame, "image_kind": self.image_kind, "last_file": self.last_file,
                "saturated_px": self.saturated_px(), "max_value": self.image.getextrema()[1] if self.image else None,
                "status": self.status, "out_dir": str(self.out_dir),
                "files": sorted(p.name for p in self.out_dir.iterdir() if p.is_file())}

    # ------------------------------------------------------------ input
    def click(self, x, y):
        self._frame = None
        hit = self.control_at(x, y)
        if self.popup:
            return self._click_popup(hit)
        if self.modals:
            return self._click_modal(hit)
        if self.focus in FIELDS and hit != self.focus:
            if not self._commit(self.focus):
                return
            self.focus = None
        if hit in FIELDS:
            self.select_all = self.focus != hit         # first click selects all, a second click puts the caret at the end
            self.focus = hit
        elif hit == "filter":
            self.popup, self.popup_pick = "filter_open", FILTERS.index(self.filter)
        elif hit == "menu.settings":
            self.popup = "settings_menu"
        elif hit == "preview":
            self._capture("preview")
        elif hit == "acquire":
            self._capture("acquired")
        elif hit == "save":
            self._open_save()
        elif hit == "export":
            self._export()

    def type(self, text):
        self._frame = None
        for ch in text:
            if ch == "\n":
                self.key("enter")
            elif ch == "\t":
                self.key("tab")
            elif self.focus and ch.isprintable():
                cur = self._text(self.focus)
                self._set_text(self.focus, ch if self.select_all else cur + ch)
                self.select_all = False

    def key(self, combo):
        self._frame = None
        k = combo.strip().lower().replace("cmd+", "ctrl+").replace("control+", "ctrl+")
        k = {"return": "enter", "esc": "escape", "back": "backspace"}.get(k, k)
        if self.popup == "filter_open":
            if k in ("up", "down"):
                self.popup_pick = (self.popup_pick + (1 if k == "down" else -1)) % len(FILTERS)
            elif k == "enter":
                self._pick_filter(FILTERS[self.popup_pick])
            elif k == "escape":
                self.popup = None
            return
        if self.popup and k == "escape":
            self.popup = None
            return
        if self.focus and k == "backspace":
            self._set_text(self.focus, "" if self.select_all else self._text(self.focus)[:-1])
            self.select_all = False
        elif self.focus and k == "ctrl+a":
            self.select_all = True
        elif self.screen == "confirm":
            if k == "enter":                            # No is the default button: never replace by accident
                self._confirm(False)
            elif k == "escape":
                self._confirm(False)
        elif self.screen == "save_dialog":
            if k == "enter":
                self._save_ok()
            elif k == "escape":
                self._close_modal()
        elif self.screen == "calibration":
            if k in ("escape", "enter"):
                self._close_modal()
        elif self.focus in FIELDS:
            if k == "enter":
                self._commit(self.focus)
                self.select_all = True
            elif k == "tab":
                if self._commit(self.focus):
                    self.focus = "gain" if self.focus == "exposure" else "exposure"
                    self.select_all = True
            elif k == "escape":
                self.texts[self.focus] = FIELDS[self.focus]["fmt"].format(self.values[self.focus])
                self.focus = None

    # ------------------------------------------------------------ actions
    def _text(self, name):
        return self.save_name if name == "save_dialog.name" else self.texts[name]

    def _set_text(self, name, text):
        if name == "save_dialog.name":
            self.save_name = text[:60]
        else:
            self.texts[name] = text[:12]

    def _commit(self, name):
        f = FIELDS[name]
        try:
            v = float(self.texts[name].strip())
            ok = f["lo"] <= v <= f["hi"]
        except ValueError:
            ok = False
        if not ok:
            self.status = (f"{f['label']} must be a number from {f['fmt'].format(f['lo'])} "
                           f"to {f['fmt'].format(f['hi'])}. Kept {f['fmt'].format(self.values[name])}.")
            self.texts[name] = f["fmt"].format(self.values[name])
            return False
        changed = v != self.values[name]
        self.values[name] = v
        self.texts[name] = f["fmt"].format(v)
        if changed:
            self.status = f"{f['label']} set to {self.texts[name]}{f['unit']}."
        return True

    def _click_popup(self, hit):
        popup, self.popup = self.popup, None          # any click closes it, and an outside click does nothing else
        if popup == "filter_open" and hit and hit.startswith("filter.option."):
            key = hit.rsplit(".", 1)[1]
            self._pick_filter(next(f for f, k in FILTER_KEYS.items() if k == key))
        elif popup == "settings_menu" and hit == "settings.calibration":
            self.modals.append("calibration")
        elif popup == "settings_menu" and hit == "settings.reset":
            self.values = {k: f["default"] for k, f in FIELDS.items()}
            self.texts = {k: f["fmt"].format(f["default"]) for k, f in FIELDS.items()}
            self.filter, self.flat_field, self.focus = "UV Trans", True, None
            self.status = "Settings reset to defaults."

    def _pick_filter(self, f):
        self.popup = None
        if f != self.filter:
            self.filter = f
            self.status = f"Filter set to {f}."

    def _click_modal(self, hit):
        top = self.modals[-1]
        if top == "calibration":
            if hit == "calibration.flat_field":
                self.flat_field = not self.flat_field
                self.status = f"Flat-field correction {'on' if self.flat_field else 'off'}."
            elif hit == "calibration.dark_frame":
                self.dark_frame = time.strftime("%H:%M:%S")
                self.status = "Dark frame done. Background offset removed."
            elif hit == "calibration.close":
                self._close_modal()
        elif top == "save_dialog":
            if hit == "save_dialog.name":
                self.select_all = self.focus != "save_dialog.name"
                self.focus = "save_dialog.name"
            elif hit == "save_dialog.ok":
                self._save_ok()
            elif hit == "save_dialog.cancel":
                self._close_modal()
        elif top == "confirm":
            if hit in ("confirm.yes", "confirm.no"):
                self._confirm(hit == "confirm.yes")
        # clicks outside the top dialog do nothing, like a real modal window

    def _close_modal(self):
        top = self.modals.pop()
        if top == "save_dialog":
            self.focus, self.pending_save = None, None
            self.status = "Save cancelled."

    def _capture(self, kind):
        v = self.values
        self.image = render_gel(v["exposure"], v["gain"], self.filter, self.flat_field, bool(self.dark_frame))
        self.image_kind = kind
        what = f"{self.texts['exposure']} s, gain {self.texts['gain']}, {self.filter}"
        if kind == "acquired":
            name = self._next_name("gel", "png")
            self.image.save(self.out_dir / name)
            self.last_file = name
            msg = f"Acquired {name} ({what})."
        else:
            msg = f"Preview: {what}."
        sat = self.saturated_px()
        self.status = msg + (f" Warning: {sat:,} saturated pixels." if sat else "")

    def _next_name(self, stem, ext):
        n = 1
        while (self.out_dir / f"{stem}_{n:04d}.{ext}").exists():
            n += 1
        return f"{stem}_{n:04d}.{ext}"

    def _open_save(self):
        if not self.image:
            self.status = "Nothing to save. Click Preview or Acquire first."
            return
        self.modals.append("save_dialog")
        self.focus, self.select_all = "save_dialog.name", True

    def _save_ok(self):
        name = self.save_name.strip()
        if not name or re.search(r"[/\\:]", name) or name.startswith("."):
            self.status = "File name can't be empty, start with a dot, or contain / \\ or :."
            return
        if "." not in name:
            name += ".png"
        if not name.lower().endswith(".png"):
            self.status = "Save writes PNG files. Use Export for TIFF."
            return
        self.save_name = name
        if (self.out_dir / name).exists():
            self.pending_save, self.focus = name, None
            self.modals.append("confirm")
            return
        self._write(name)

    def _write(self, name):
        self.image.save(self.out_dir / name)
        self.last_file = name
        self.modals = [m for m in self.modals if m not in ("save_dialog", "confirm")]
        self.focus, self.pending_save = None, None
        self.status = f"Saved {name}."

    def _confirm(self, yes):
        name = self.pending_save
        self.modals.pop()                       # back to the Save dialog
        if yes:
            self._write(name)
        else:
            self.pending_save = None
            self.focus, self.select_all = "save_dialog.name", True
            self.status = f"Not replaced. {name} is unchanged."

    def _export(self):
        if not self.image:
            self.status = "Nothing to export. Click Preview or Acquire first."
            return
        name = self._next_name("export", "tif")
        self.image.save(self.out_dir / name)
        self.status = f"Exported {name}."

    # ------------------------------------------------------------ drawing
    def frame(self):
        """The whole 1280x800 window as an RGB image."""
        if self._frame is None:
            self._frame = self._draw()
        return self._frame.copy()

    def _draw(self):
        im = Image.new("RGB", (W, H), FACE)
        d = ImageDraw.Draw(im)
        self._draw_title(im, d)
        for name, label in (("menu.file", "File"), ("menu.settings", "Settings"), ("menu.help", "Help")):
            b = MAIN[name]
            on = name == "menu.settings" and self.popup == "settings_menu"
            if on:
                d.rectangle(b, fill=SELECT)
            d.text((b[0] + 8, b[1] + 4), label, font=F14, fill=LIGHT if on else (TEXT if name == "menu.settings" else GREY))
        d.line((0, 55, W, 55), fill=SHADOW)

        _group(d, (24, 76, 620, 330), "Acquisition")
        for name, f in FIELDS.items():
            b = MAIN[name]
            d.text((40, b[1] + 6), f["label"], font=F14, fill=TEXT)
            self._draw_field(d, b, self.texts[name], self.focus == name)
        d.text((40, 206), "Filter", font=F14, fill=TEXT)
        b = MAIN["filter"]
        _sunken(d, b, fill=LIGHT)
        d.text((b[0] + 6, b[1] + 6), self.filter, font=F14, fill=TEXT)
        _raised(d, (b[2] - 26, b[1] + 2, b[2] - 2, b[3] - 2))
        ax, ay = b[2] - 14, b[1] + 13
        d.polygon([(ax - 5, ay - 2), (ax + 5, ay - 2), (ax, ay + 4)], fill=TEXT)
        for name, label in (("preview", "Preview"), ("acquire", "Acquire"), ("save", "Save"), ("export", "Export")):
            _button(d, MAIN[name], label)

        _group(d, MAIN["image_info"], "Image")
        sat = self.saturated_px()
        info = [("Last file", self.last_file or "none"), ("Folder", _clip_left(str(self.out_dir), 52)),
                ("Showing", {"preview": "preview (not saved)", "acquired": "acquired image"}.get(self.image_kind, "nothing yet")),
                ("Max value", str(self.image.getextrema()[1]) if self.image else "-"),
                ("Saturated pixels", f"{sat:,}" if self.image else "-"),
                ("Flat-field", "on" if self.flat_field else "off"),
                ("Dark frame", self.dark_frame or "never")]
        for i, (k, v) in enumerate(info):
            d.text((44, 376 + 24 * i), k + ":", font=F14, fill=TEXT)
            d.text((200, 376 + 24 * i), v, font=F14, fill=(200, 0, 0) if k == "Saturated pixels" and sat else TEXT)

        self._draw_panel(im, d)
        b = MAIN["status_line"]
        _sunken(d, (b[0] + 2, b[1] + 2, b[2] - 2, b[3] - 2), fill=FACE)
        d.text((b[0] + 10, b[1] + 6), self.status, font=F14, fill=TEXT)

        if self.popup == "filter_open":
            _box(d, (200, 230, 400, 320), fill=LIGHT)
            for i, f in enumerate(FILTERS):
                ob = FILTER_OPEN[f"filter.option.{FILTER_KEYS[f]}"]
                if i == self.popup_pick:
                    d.rectangle((ob[0] + 1, ob[1] + 1, ob[2] - 2, ob[3] - 2), fill=SELECT)
                d.text((ob[0] + 6, ob[1] + 7), f, font=F14, fill=LIGHT if i == self.popup_pick else TEXT)
        if self.popup == "settings_menu":
            _raised(d, (62, 54, 262, 114))
            d.text((72, 61), "Calibration...", font=F14, fill=TEXT)
            d.text((72, 91), "Reset to defaults", font=F14, fill=TEXT)
        for m in self.modals:
            {"calibration": self._draw_calibration, "save_dialog": self._draw_save,
             "confirm": self._draw_confirm}[m](d)
        return im

    def _draw_title(self, im, d):
        bar = Image.linear_gradient("L").rotate(90).resize((W, 30))
        im.paste(Image.composite(Image.new("RGB", (W, 30), TITLE_B), Image.new("RGB", (W, 30), TITLE_A), bar), (0, 0))
        d.text((10, 6), TITLE, font=F16, fill=LIGHT)
        for i, mark in enumerate(("_", "o", "x")):
            x = W - 72 + 22 * i
            _raised(d, (x, 6, x + 18, 24))
            d.text((x + 5, 5), mark, font=F14, fill=TEXT)

    def _draw_field(self, d, b, text, focused):
        _sunken(d, b, fill=LIGHT)
        if focused and self.select_all and text:
            w = d.textlength(text, font=F14)
            d.rectangle((b[0] + 5, b[1] + 5, b[0] + 7 + w, b[3] - 5), fill=SELECT)
            d.text((b[0] + 6, b[1] + 6), text, font=F14, fill=LIGHT)
        else:
            d.text((b[0] + 6, b[1] + 6), text, font=F14, fill=TEXT)
            if focused:
                x = b[0] + 7 + d.textlength(text, font=F14)
                d.line((x, b[1] + 6, x, b[3] - 6), fill=TEXT)

    def _draw_panel(self, im, d):
        b = MAIN["image_panel"]
        _sunken(d, b, fill=(24, 24, 24))
        if not self.image:
            d.text((b[0] + 220, b[1] + 320), "No image. Click Preview.", font=F16, fill=(160, 160, 160))
            return
        rgb = self.image.convert("RGB")
        rgb.paste((255, 0, 0), mask=self.image.point(lambda v: 255 if v == 255 else 0))
        im.paste(rgb, GEL_AT)
        label = "PREVIEW (not saved)" if self.image_kind == "preview" else (self.last_file or "")
        d.text((GEL_AT[0], b[1] + 10), label, font=F14, fill=(230, 230, 230))

    def _dialog(self, d, b, title):
        _raised(d, b)
        d.rectangle((b[0] + 3, b[1] + 3, b[2] - 4, b[1] + 26), fill=TITLE_A)
        d.text((b[0] + 10, b[1] + 6), title, font=F14, fill=LIGHT)

    def _draw_calibration(self, d):
        self._dialog(d, CALIBRATION["calibration.dialog"], "Calibration")
        cb = (420, 260, 440, 280)
        _sunken(d, cb, fill=LIGHT)
        if self.flat_field:
            d.line((424, 270, 429, 276), fill=TEXT, width=2)
            d.line((429, 276, 437, 263), fill=TEXT, width=2)
        d.text((450, 262), "Flat-field correction", font=F14, fill=TEXT)
        _button(d, CALIBRATION["calibration.dark_frame"], "Run dark frame")
        d.text((620, 332), f"Last dark frame: {self.dark_frame or 'never'}", font=F14, fill=TEXT)
        d.text((420, 400), "Flat-field evens out the corners of the image.", font=F12, fill=DARK)
        d.text((420, 420), "A dark frame removes the camera's background offset.", font=F12, fill=DARK)
        _button(d, CALIBRATION["calibration.close"], "Close")

    def _draw_save(self, d):
        self._dialog(d, SAVE_DIALOG["save_dialog.dialog"], "Save image as")
        d.text((464, 298), "File name:", font=F14, fill=TEXT)
        self._draw_field(d, SAVE_DIALOG["save_dialog.name"], self.save_name, self.focus == "save_dialog.name")
        d.text((464, 362), "Folder: " + _clip_left(str(self.out_dir), 44), font=F12, fill=DARK)
        _button(d, SAVE_DIALOG["save_dialog.ok"], "OK")
        _button(d, SAVE_DIALOG["save_dialog.cancel"], "Cancel")

    def _draw_confirm(self, d):
        self._dialog(d, CONFIRM["confirm.dialog"], "Confirm Save As")
        d.text((494, 360), f"{self.pending_save} already exists.", font=F14, fill=TEXT)
        d.text((494, 382), "Do you want to replace it?", font=F14, fill=TEXT)
        _button(d, CONFIRM["confirm.yes"], "Yes")
        _button(d, CONFIRM["confirm.no"], "No", default=True)


# ------------------------------------------------------------------ widget drawing
def _raised(d, b):
    d.rectangle(b, fill=FACE)
    d.line((b[0], b[3] - 1, b[0], b[1], b[2] - 1, b[1]), fill=LIGHT)
    d.line((b[0], b[3] - 1, b[2] - 1, b[3] - 1, b[2] - 1, b[1]), fill=DARK)
    d.line((b[0] + 1, b[3] - 2, b[2] - 2, b[3] - 2, b[2] - 2, b[1] + 1), fill=SHADOW)


def _sunken(d, b, fill):
    d.rectangle(b, fill=fill)
    d.line((b[0], b[3] - 1, b[0], b[1], b[2] - 1, b[1]), fill=SHADOW)
    d.line((b[0], b[3] - 1, b[2] - 1, b[3] - 1, b[2] - 1, b[1]), fill=LIGHT)


def _box(d, b, fill):
    d.rectangle((b[0], b[1], b[2] - 1, b[3] - 1), fill=fill, outline=TEXT)


def _button(d, b, label, default=False):
    _raised(d, b)
    if default:
        d.rectangle((b[0], b[1], b[2] - 1, b[3] - 1), outline=TEXT)
    w = d.textlength(label, font=F14)
    d.text(((b[0] + b[2] - w) / 2, (b[1] + b[3]) / 2 - 8), label, font=F14, fill=TEXT)


def _group(d, b, title):
    d.rectangle((b[0], b[1], b[2] - 1, b[3] - 1), outline=SHADOW)
    d.rectangle((b[0] + 1, b[1] + 1, b[2] - 2, b[3] - 2), outline=LIGHT)
    w = d.textlength(title, font=F14)
    d.rectangle((b[0] + 10, b[1] - 8, b[0] + 18 + w, b[1] + 8), fill=FACE)
    d.text((b[0] + 14, b[1] - 8), title, font=F14, fill=TEXT)


def _clip_left(s, n):
    return s if len(s) <= n else "..." + s[-(n - 3):]
