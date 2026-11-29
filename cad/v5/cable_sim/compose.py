"""Live graphs beside the Blender frames -> MP4, plus the still graph sheet.
usage: python3 compose.py video|still"""
import sys, os, pickle, glob, subprocess, numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = "/mnt/skills/examples/canvas-design/canvas-fonts"
for f in ("InstrumentSans-Regular", "InstrumentSans-Bold", "BricolageGrotesque-Bold", "BricolageGrotesque-Regular",
          "JetBrainsMono-Regular"):
    fm.fontManager.addfont(f"{FONTS}/{f}.ttf")
plt.rcParams.update({"font.family": "Instrument Sans", "font.size": 10.5, "axes.linewidth": 0.8,
                     "axes.edgecolor": "#b9b5ac", "xtick.color": "#666666", "ytick.color": "#666666",
                     "axes.labelcolor": "#666666", "text.color": "#191919"})
SURF, INK, INK2, GRID, BAND = "#fbfaf7", "#191919", "#666666", "#e7e3db", "#ebe7de"
BLUE, ORANGE, REF = "#257de0", "#f47230", "#8d877c"
MONO = "JetBrains Mono"

D = pickle.load(open(os.path.join(HERE, "runs/video.pkl"), "rb"))
FR, FPS, L0 = D["frames"], D["fps"], D["l0"]
n = len(FR)
T = np.arange(n) / FPS
TILT = np.array([f["t"] for f in FR])
FMAG = np.array([f["F_plug_mag"] for f in FR])
PULL = np.array([f["pull"] for f in FR])
TAU = np.array([f["tau"] for f in FR])
RMIN = np.array([f["Rmin"] for f in FR])
AX = np.array([f["T"] for f in FR])                    # axial force per segment, tie -> plug
nseg = AX.shape[1]
DIST = (nseg - np.arange(nseg) - 0.5) * L0             # distance from the plug end
AX, DIST = AX[:, 1:-1], DIST[1:-1]                     # drop the two clamped segments
ENV_LO, ENV_HI = AX.min(0), AX.max(0)


def style(ax, title, xlabel=None, ylabel=None):
    ax.set_facecolor(SURF)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(True, color=GRID, lw=0.7)
    ax.set_axisbelow(True)
    ax.set_title(title, loc="left", fontsize=12.5, fontweight="bold", color=INK, pad=8)
    if xlabel:
        ax.set_xlabel(xlabel, fontsize=9.5)
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=9.5)
    ax.tick_params(labelsize=9, length=3)
    for lab in ax.get_xticklabels() + ax.get_yticklabels():
        lab.set_fontfamily(MONO)


def build(W=8.8, H=10.8, dpi=100, still=False):
    fig = plt.figure(figsize=(W, H), dpi=dpi, facecolor=SURF)
    gs = fig.add_gridspec(3, 2, height_ratios=[0.55, 1, 1], left=0.085, right=0.975, top=0.855, bottom=0.085,
                          hspace=0.52, wspace=0.30)
    A = {}
    # header
    fig.text(0.04, 0.955, "Nod v5a: screen cable test", fontsize=21, fontfamily="Bricolage Grotesque",
             fontweight="bold", color=INK)
    fig.text(0.04, 0.925, "8 wires, 28 AWG, taped to the battery 12.5 mm behind the pivot, 23 mm free",
             fontsize=10.5, color=INK2)
    A["tilt_txt"] = fig.text(0.975, 0.938, "", fontsize=34, fontfamily="Bricolage Grotesque", fontweight="bold",
                             color=INK, ha="right", va="center")
    fig.text(0.975, 0.902, "screen tilt", fontsize=9.5, color=INK2, ha="right")
    # tilt strip
    ax = fig.add_subplot(gs[0, :]); A["ax_t"] = ax
    style(ax, "Screen tilt over the run", None, "deg")
    ax.plot(T, TILT, color=GRID, lw=2.0)
    A["tilt"], = ax.plot([], [], color=INK, lw=2.0)
    A["tilt_dot"], = ax.plot([], [], "o", ms=8, color=INK, mec=SURF, mew=2)
    ax.set_xlim(0, T[-1]); ax.set_ylim(8, 57); ax.set_yticks([15, 30, 50]); ax.set_xticklabels([])
    # A: plug force
    ax = fig.add_subplot(gs[1, 0]); A["ax_f"] = ax
    style(ax, "Force on the screen plug", "time (s)", "N")
    ax.axhline(0, color=REF, lw=0.9)
    A["fmag"], = ax.plot([], [], color=BLUE, lw=2)
    A["pull"], = ax.plot([], [], color=ORANGE, lw=2)
    A["fmag_lab"] = ax.text(0, 0, "", fontsize=9.5, color=INK, va="center")
    A["pull_lab"] = ax.text(0, 0, "", fontsize=9.5, color=INK, va="center")
    ax.set_xlim(0, T[-1] * 1.30); ax.set_ylim(-0.6, 1.0)
    ax.text(0.02, 0.96, "PH-type plug, friction hold only. A compatible\npart is rated 8.8 N min. pull-out (off scale)",
            transform=ax.transAxes, fontsize=8.5, color=INK2, va="top")
    ax.text(0.02, 0.05, "below 0 = pushing the plug in", transform=ax.transAxes, fontsize=8.5, color=INK2)
    # B: bend radius
    ax = fig.add_subplot(gs[1, 1]); A["ax_r"] = ax
    style(ax, "Tightest bend in the cable", "time (s)", "radius (mm)")
    for y, lab in ((12.0, "10 x wire dia., long life"), (7.2, "6 x wire dia., minimum")):
        ax.axhline(y, color=REF, lw=1.0, ls=(0, (4, 3)))
        ax.text(T[-1] * 0.02, y + 0.35, lab, fontsize=8.5, color=INK2)
    A["r"], = ax.plot([], [], color=BLUE, lw=2)
    A["r_lab"] = ax.text(0, 0, "", fontsize=9.5, color=INK, va="center")
    ax.set_xlim(0, T[-1] * 1.22); ax.set_ylim(0, 14)
    # C: torque vs tilt
    ax = fig.add_subplot(gs[2, 0]); A["ax_q"] = ax
    style(ax, "Cable torque on the screen", "screen tilt (deg)", "N mm")
    for sgn in (1, -1):
        ax.axhspan(sgn * 8, sgn * 12, color=BAND, lw=0)
    ax.text(13.5, 10, "hinge brake 8 to 12", fontsize=8.5, color=INK2, va="center")
    ax.text(13.5, -10, "hinge brake 8 to 12", fontsize=8.5, color=INK2, va="center")
    ax.axhline(0, color=REF, lw=0.9)
    A["q"], = ax.plot([], [], color=BLUE, lw=2)
    A["q_dot"], = ax.plot([], [], "o", ms=8, color=BLUE, mec=SURF, mew=2)
    ax.set_xlim(12, 53); ax.set_ylim(-13.5, 13.5); ax.set_xticks([15, 30, 50])
    ax.text(0.98, 0.60, "+ leans it back\n- pushes it upright", transform=ax.transAxes, fontsize=8.5,
            color=INK2, ha="right", va="center")
    # D: axial force along the cable
    ax = fig.add_subplot(gs[2, 1]); A["ax_a"] = ax
    style(ax, "Tension along the cable", "distance from the plug (mm)", "N")
    ax.fill_between(DIST, ENV_LO, ENV_HI, color=BAND, lw=0, step="mid")
    ax.axhline(0, color=REF, lw=0.9)
    A["ax_line"], = ax.plot([], [], color=BLUE, lw=2, drawstyle="steps-mid")
    ax.set_xlim(0, DIST.max() + 1.5); ax.set_ylim(-0.8, 0.3)
    ax.text(0.98, 0.93, "band = range over the run\nbelow 0 = cable pushing", transform=ax.transAxes,
            fontsize=8.5, color=INK2, ha="right", va="top")
    A["ax_lab_l"] = ax.text(0.5, -0.66, "plug", fontsize=8.5, color=INK2)
    ax.text(DIST.max() - 4.6, -0.66, "battery tape", fontsize=8.5, color=INK2)
    fig.text(0.04, 0.025, "Quasi-static simulation on the v5a CAD. Copper strands yield (annealed, 69 MPa); "
             "PVC insulation 25 MPa. Per pin, divide forces by 8.", fontsize=8.5, color=INK2)
    return fig, A


def update(A, i, still=False):
    j = i + 1
    A["tilt_txt"].set_text(f"{TILT[i]:.1f}°")
    A["tilt"].set_data(T[:j], TILT[:j]); A["tilt_dot"].set_data([T[i]], [TILT[i]])
    A["fmag"].set_data(T[:j], FMAG[:j]); A["pull"].set_data(T[:j], PULL[:j])
    xo = T[i] + 0.15
    A["fmag_lab"].set_position((xo, FMAG[i] + 0.04)); A["fmag_lab"].set_text(f"total {FMAG[i]:.2f}")
    A["pull_lab"].set_position((xo, PULL[i] - 0.06)); A["pull_lab"].set_text(f"pull-out {PULL[i]:+.2f}")
    A["r"].set_data(T[:j], RMIN[:j])
    A["r_lab"].set_position((T[i] + 0.15, RMIN[i] - 0.9)); A["r_lab"].set_text(f"{RMIN[i]:.1f}")
    A["q"].set_data(TILT[:j], TAU[:j]); A["q_dot"].set_data([TILT[i]], [TAU[i]])
    A["ax_line"].set_data(DIST, AX[i])


def panel_rgb(fig):
    fig.canvas.draw()
    return Image.frombuffer("RGBA", fig.canvas.get_width_height(), fig.canvas.buffer_rgba()).convert("RGB")


def video():
    fig, A = build()
    out = os.path.join(HERE, "comp"); os.makedirs(out, exist_ok=True)
    cap = ImageFont.truetype(f"{FONTS}/InstrumentSans-Regular.ttf", 22)
    frames = sorted(glob.glob(os.path.join(HERE, "frames", "f*.png")))
    have = {int(os.path.basename(p)[1:5]) for p in frames}
    for i in range(n):
        if i not in have:
            raise SystemExit(f"missing render frame {i}")
        update(A, i)
        right = panel_rgb(fig)
        canvas = Image.new("RGB", (1920, 1080), SURF)
        r = Image.open(os.path.join(HERE, "frames", f"f{i:04d}.png")).convert("RGB").resize((1040, 1040), Image.LANCZOS)
        canvas.paste(r, (20, 20))
        canvas.paste(right, (1040, 0))
        d = ImageDraw.Draw(canvas)
        d.text((48, 1000), "Lid off, lid-side walls cut away to show the cable", font=cap, fill=(245, 243, 238))
        canvas.save(os.path.join(out, f"c{i:04d}.png"))
    plt.close(fig)
    dst = os.path.join(HERE, "nod_v5a_cable_test.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", os.path.join(out, "c%04d.png"),
                    "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                    dst], check=True)
    print(dst)


def still():
    fig, A = build(W=8.8, H=10.8, dpi=150)
    update(A, n - 1)
    A["tilt_txt"].set_text("15-50°")
    A["fmag_lab"].set_text(""); A["pull_lab"].set_text(""); A["r_lab"].set_text("")
    A["q_dot"].set_data([], []); A["tilt_dot"].set_data([], [])
    A["ax_line"].set_data([], [])
    ax = A["ax_a"]
    for tt, col, lab in ((15.0, ORANGE, "at 15\u00b0"), (50.0, BLUE, "at 50\u00b0")):
        k = int(np.where(np.isclose(TILT, tt))[0][0])
        ax.plot(DIST, AX[k], color=col, lw=2, drawstyle="steps-mid")
        if tt == 15.0:
            ax.text(3.0, np.interp(3.0, DIST[::-1], AX[k][::-1]) + 0.04, lab, fontsize=9.5, va="bottom")
        else:
            ax.text(2.0, np.interp(2.0, DIST[::-1], AX[k][::-1]) - 0.06, lab, fontsize=9.5, va="top")
    # still: label the series ends instead of the moving readouts
    ax = A["ax_f"]
    ax.text(T[-1] + 0.15, FMAG[-1], "total", fontsize=9.5, va="center")
    ax.text(T[-1] + 0.15, PULL[-1], "pull-out", fontsize=9.5, va="center")
    fig.savefig(os.path.join(HERE, "nod_v5a_cable_graphs.png"), facecolor=SURF)
    print("still saved")


if __name__ == "__main__":
    {"video": video, "still": still}[sys.argv[1]]()
