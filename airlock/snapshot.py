"""Turn one screen frame into a snapshot message (spec/formats.md, "Snapshot, key -> app").

    {"type": "snapshot", "v": 1, "window": ..., "fields": {...}, "buttons": [...], "dialogs": [...],
     "image": {"saturated": ..., "mean": ..., "sharpness": ...}, "unreadable": [...]}

Everything comes from pixels and the instrument's profile, never from the program's own state:
  window     OCR of the title bar
  fields     OCR of each visible field, keyed by the profile's field name (its label)
  buttons    labels of buttons whose box reads as their label right now
  dialogs    labels of dialogs whose title strip reads as their name
  image      numbers from the image panel, computed with numpy:
               saturated  fraction of pixels at max (or painted in the profile's saturated_color),
                          3 significant figures so a little clipping never shows as 0
               mean       mean brightness, 0 to 1
               sharpness  how steep the sharpest edges are against the image's own range, 0 to 1
                          (1 = dark to bright within one pixel), so it doesn't change with exposure
             null when the panel shows no image, or a dialog or menu covers it
  unreadable names of regions that OCR couldn't read with confidence. Never a guessed value.

OCR uses the Tesseract program (brew install tesseract) through pytesseract.
"""
import re

import numpy as np
from PIL import Image, ImageOps

VERSION = 1
MIN_CONF = 60            # Tesseract word confidence (0..100) below which a read counts as unreadable
SCALE = 3                # upscale crops before OCR; small UI fonts read much better
NUMBER = re.compile(r"^-?(\d+\.?\d*|\.\d+)$")


class OcrUnavailable(RuntimeError):
    pass


# ------------------------------------------------------------------ OCR
def _tess():
    import pytesseract
    try:
        pytesseract.get_tesseract_version()
    except pytesseract.TesseractNotFoundError:
        raise OcrUnavailable("Tesseract isn't installed. Run: brew install tesseract") from None
    return pytesseract


def _clean(crop):
    """Dark text on a white background, as grayscale. Handles light-on-dark text and selected text."""
    rgb = np.asarray(crop.convert("RGB")).astype(int)
    gray = (rgb @ [299, 587, 114]) // 1000
    if np.median(gray) < 128:                        # light text on a dark background (title bars)
        gray = 255 - gray
    else:                                            # selected text: white on a dark blue highlight
        sel = (rgb[..., 2] - rgb[..., 0] > 50) & (gray < 120)
        if sel.sum() > 20:
            ys, xs = np.nonzero(sel)
            y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
            gray[y0:y1, x0:x1] = 255 - gray[y0:y1, x0:x1]
    gray = _drop_caret(gray)
    return gray.astype(np.uint8)


def _drop_caret(gray):
    """A text caret is a lone 1 px column of ink taller than the text. OCR reads it as 1, l or |."""
    ink = gray < 128
    h = ink.shape[0]
    cols = ink.sum(axis=0)
    out = gray.copy()
    for x in range(1, ink.shape[1] - 1):
        if cols[x] >= 0.6 * h and cols[x - 1] == 0 and cols[x + 1] == 0:
            out[:, x] = 255
    return out


def read_text(pytesseract, crop, numeric=False, psm=7):
    """Returns (text, ok). ok is False when there is ink but OCR can't read it with confidence.
    An empty box returns ("", True). psm 7 reads one line; 6 reads a block of lines."""
    g = _clean(crop)
    if not (g < 128).any():
        return "", True
    img = Image.fromarray(g).resize((g.shape[1] * SCALE, g.shape[0] * SCALE), Image.LANCZOS)
    img = ImageOps.expand(ImageOps.autocontrast(img), border=24, fill=255)
    cfg = f"--psm {psm}" + (" -c tessedit_char_whitelist=0123456789.-" if numeric else "")
    d = pytesseract.image_to_data(img, config=cfg, output_type=pytesseract.Output.DICT)
    words = [(w.strip(), float(c)) for w, c in zip(d["text"], d["conf"]) if w.strip() and float(c) >= 0]
    if not words or min(c for _, c in words) < MIN_CONF:
        return " ".join(w for w, _ in words), False
    return " ".join(w for w, _ in words), True


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _crop(frame, box):
    return frame.crop(tuple(box))


def _inset(box, n=3):
    return (box[0] + n, box[1] + n, box[2] - n, box[3] - n)


def _overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def screen_text(frame, prof):
    """OCR of the main screen's read-only text regions (status line, info), for wait_for.
    frame is the instrument window. Low-confidence words are kept: this is only searched, never reported."""
    tess = _tess()
    out = []
    for r in prof.regions["main"].values():
        if r.kind == "text" and r.name not in ("title_bar", "image_panel"):
            out.append(read_text(tess, frame.crop(tuple(r.box)), psm=6)[0])
    return " ".join(out)


# ------------------------------------------------------------------ image numbers
def image_numbers(frame, box, saturated_color=None):
    """saturated, mean and sharpness for the image inside box, rounded to 3 places."""
    rgb = np.asarray(frame.crop(tuple(box)).convert("RGB")).astype(float) / 255
    gray = rgb @ np.array([0.299, 0.587, 0.114])
    at_max = gray >= 1.0
    if saturated_color is not None:
        painted = np.all(np.abs(rgb - np.array(saturated_color) / 255) < 1e-6, axis=-1)
        gray[painted] = 1.0
        at_max |= painted
    gy, gx = np.gradient(gray)
    lo, hi = np.percentile(gray, [1, 99.5])
    rng = hi - lo
    # central differences: a one-pixel step from lo to hi gives a gradient of rng / 2
    sharp = 0.0 if rng < 0.02 else min(1.0, 2 * float(np.percentile(np.hypot(gx, gy), 99)) / float(rng))
    # saturated keeps 3 significant figures, so a few clipped pixels never round down to 0
    return {"saturated": float(f"{float(at_max.mean()):.3g}"), "mean": round(float(gray.mean()), 3),
            "sharpness": round(sharp, 3)}


# ------------------------------------------------------------------ the snapshot
def window(frame, prof):
    """Cut the instrument window out of the captured screen."""
    if frame.size == (prof.width, prof.height) and prof.origin == (0, 0):
        return frame
    x1, y1, x2, y2 = prof.window_box
    if x2 > frame.size[0] or y2 > frame.size[1]:
        raise ValueError(f"the screen is {frame.size[0]}x{frame.size[1]}, too small for the {prof.width}x{prof.height} "
                         f"window at ({x1}, {y1}) in the profile")
    return frame.crop((x1, y1, x2, y2))


def snapshot(frame, prof):
    """frame: the captured screen (PIL image). prof: airlock.profile.Profile. Returns the snapshot dict.
    Only the instrument window (the profile's window box) is read."""
    frame = window(frame, prof)
    tess = _tess()
    frame = frame.convert("RGB")
    unreadable = []

    def label_reads(box, label):
        text, _ = read_text(tess, _crop(frame, box))
        return _norm(text) == _norm(label) and bool(_norm(label))

    # which dialogs and menus are open
    dialogs, overlays, open_screens = [], [], {"main"}
    for screen, regions in prof.regions.items():
        if screen == "main":
            continue
        dlg = next((r for r in regions.values() if r.kind == "dialog"), None)
        if dlg:
            if label_reads(dlg.info.get("title", dlg.box), dlg.info.get("label", dlg.name)):
                dialogs.append(dlg.info.get("label", dlg.name))
                overlays.append((screen, dlg.box))
                open_screens.add(screen)
        else:                                       # a popup menu or list: open if any item reads right
            items = [r for r in regions.values() if r.kind == "button"]
            if any(label_reads(r.info.get("text_box", _inset(r.box)), r.info.get("label", r.name)) for r in items):
                xs = [r.box for r in items]
                overlays.append((screen, (min(b[0] for b in xs), min(b[1] for b in xs),
                                          max(b[2] for b in xs), max(b[3] for b in xs))))
                open_screens.add(screen)

    def covered(region):
        return any(s != region.screen and _overlaps(region.box, box) for s, box in overlays)

    # window title
    window = None
    tb = prof.regions["main"].get("title_bar")
    if tb:
        text, ok = read_text(tess, _crop(frame, tb.info.get("text_box", tb.box)))
        if ok and text:
            window = text
        else:
            unreadable.append("window")

    fields, buttons = {}, []
    for screen in prof.regions:
        if screen not in open_screens:
            continue
        for r in prof.regions[screen].values():
            name = r.info.get("label", r.name)
            if r.kind == "button":
                if not covered(r) and label_reads(r.info.get("text_box", _inset(r.box)), name):
                    buttons.append(name)
            elif r.kind in ("field", "dropdown") and not covered(r):
                numeric = "range" in r.info
                text, ok = read_text(tess, _crop(frame, r.info.get("text_box", _inset(r.box))), numeric=numeric)
                text = " ".join(text.split())
                if ok and numeric and text and not NUMBER.match(text):
                    ok = False
                if ok and r.kind == "dropdown" and text not in r.info.get("options", [text]):
                    ok = False
                if ok:
                    fields[name] = text
                else:
                    unreadable.append(name)

    # image numbers
    image = None
    panel = prof.regions["main"].get("image_panel")
    if panel and not covered(panel) and not any(_overlaps(panel.info.get("image_at", panel.box), b) for _, b in overlays):
        empty = panel.info.get("empty_text")
        shows_empty = False
        if empty and panel.info.get("empty_box"):
            text, _ = read_text(tess, _crop(frame, panel.info["empty_box"]))
            shows_empty = _norm(empty) in _norm(text)
        if not shows_empty:
            image = image_numbers(frame, panel.info.get("image_at", panel.box), panel.info.get("saturated_color"))

    return {"type": "snapshot", "v": VERSION, "window": window, "fields": fields, "buttons": buttons,
            "dialogs": dialogs, "image": image, "unreadable": unreadable}
