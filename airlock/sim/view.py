"""Show the fake ImageLab window live and use it by hand.

    python -m airlock.sim.view [--out DIR] [--scale 0.75]

Click anywhere in the window and type, just like the real program. The status line at the bottom says
what happened. The terminal prints each click with the control under it, to help with profiles.
"""
import argparse
import base64
import contextlib
import io
import sys
import tkinter as tk

from .fake_imagelab import H, W, FakeImageLab

SPECIAL = {"Return": "enter", "KP_Enter": "enter", "Tab": "tab", "Escape": "escape", "BackSpace": "backspace",
           "Up": "up", "Down": "down", "Left": "left", "Right": "right", "Delete": "delete"}


def to_photo(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=1)
    return tk.PhotoImage(data=base64.b64encode(buf.getvalue()))


def show(app, scale=1.0, lock=None, poll_ms=0, stop=None, close_after=0):
    """Open a window on app (a FakeImageLab) and run Tk until it closes. Must run on the main thread.
    lock: held while touching app, when something else drives it too (nod airlock run --view).
    poll_ms: redraw this often, to show changes made by someone else. stop(): checked on each poll;
    when it returns True the window closes."""
    s = scale
    lock = lock or contextlib.nullcontext()
    root = tk.Tk()
    root.title("ImageLab 4.2 (simulated) viewer")
    root.resizable(False, False)
    label = tk.Label(root, borderwidth=0, highlightthickness=0, cursor="arrow")
    label.pack()
    holder = {}

    def refresh():
        with lock:
            img = app.frame()
        if s != 1.0:
            img = img.resize((round(W * s), round(H * s)))
        holder["photo"] = to_photo(img)          # keep a reference, or Tk drops the image
        label.configure(image=holder["photo"])

    def on_click(e):
        x, y = int(e.x / s), int(e.y / s)
        with lock:
            print(f"click ({x}, {y}) {app.control_at(x, y) or '-'}", flush=True)
            app.click(x, y)
        refresh()

    def on_key(e):
        ctrl = e.state & 0x4 or e.state & 0x8          # Control, or Command on a Mac
        with lock:
            if e.keysym in SPECIAL:
                app.key(("ctrl+" if ctrl else "") + SPECIAL[e.keysym])
            elif ctrl and len(e.keysym) == 1:
                app.key("ctrl+" + e.keysym.lower())
            elif e.char and e.char.isprintable():
                app.type(e.char)
            else:
                return None
        refresh()
        return "break"                              # keep Tab from moving Tk's own focus

    def poll():
        if stop and stop():
            root.destroy()
            return
        refresh()
        root.after(poll_ms, poll)

    label.bind("<Button-1>", on_click)
    root.bind("<Key>", on_key)
    refresh()
    if poll_ms:
        root.after(poll_ms, poll)
    if close_after:
        root.after(close_after, root.destroy)
    root.mainloop()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m airlock.sim.view", description="Use the fake ImageLab by hand.")
    ap.add_argument("--out", help="folder for acquired, saved and exported files (default: a folder in your temp dir)")
    ap.add_argument("--scale", type=float, default=1.0, help="draw the window smaller or bigger, e.g. 0.75")
    ap.add_argument("--close-after", type=int, default=0, metavar="MS", help=argparse.SUPPRESS)  # for smoke tests
    args = ap.parse_args(argv)

    app = FakeImageLab(args.out)
    print(f"Fake ImageLab is running. Files go to {app.out_dir}", flush=True)
    show(app, args.scale, close_after=args.close_after)
    return 0


if __name__ == "__main__":
    sys.exit(main())
