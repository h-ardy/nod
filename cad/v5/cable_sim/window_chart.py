"""Slack window: how the free length changes plug pull, screen torque and bend radius (set at 50 deg)."""
import pickle, numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import compose as C      # fonts, colours, style()

runs = [o for o in pickle.load(open("runs/sens.pkl", "rb")) if o["name"] == "A50"] + \
       [o for o in pickle.load(open("runs/window50.pkl", "rb")) if o["name"] == "A50"]
rows = []
for o in runs:
    r = o["rec"]
    pull = max(m["pull"] for m in r); tau = max(abs(m["tau"]) for m in r); R = min(m["Rmin"] for m in r)
    rows.append((o["L"], pull, tau, R))
rows.sort()
L, PULL, TAU, R = map(np.array, zip(*rows))
for row in rows:
    print("L=%.1f  max pull-out %+.2f N  max |torque| %.1f N mm  min bend %.1f mm" % row)
fig, axs = plt.subplots(1, 3, figsize=(13.5, 4.6), dpi=150, facecolor=C.SURF)
fig.subplots_adjust(left=0.06, right=0.985, top=0.74, bottom=0.16, wspace=0.32)
fig.text(0.06, 0.93, "How much free cable to leave", fontsize=19, fontfamily="Bricolage Grotesque", fontweight="bold")
fig.text(0.06, 0.865, "Free length = cable between the tape under the plug and the tape on the battery. "
         "Each point is two full 15-50° cycles, set at the 50° stop.", fontsize=10.5, color=C.INK2)
WIN = (22.5, 24.0)
for ax in axs:
    ax.axvspan(*WIN, color="#e3eefb", lw=0)
ax = axs[0]; C.style(ax, "Pull on the screen plug", "free length (mm)", "N, max over the cycles")
ax.axhline(0, color=C.REF, lw=0.9)
ax.plot(L, PULL, "-o", color=C.BLUE, lw=2, ms=6, mec=C.SURF, mew=1.5)
ax.set_ylim(-0.5, max(1.5, PULL.max() * 1.15))
ax.text(0.97, 0.93, "above 0 = pulling out\nbelow 0 = pushing in", transform=ax.transAxes, ha="right", va="top", fontsize=8.5, color=C.INK2)
ax = axs[1]; C.style(ax, "Torque on the screen", "free length (mm)", "N mm, largest either way")
ax.axhspan(8, 12, color=C.BAND, lw=0); ax.text(26.7, 10, "hinge brake 8 to 12", fontsize=8.5, color=C.INK2, va="center", ha="right")
ax.plot(L, TAU, "-o", color=C.BLUE, lw=2, ms=6, mec=C.SURF, mew=1.5)
ax.set_ylim(0, max(14, TAU.max() * 1.1))
ax = axs[2]; C.style(ax, "Tightest bend", "free length (mm)", "radius (mm), min over the cycles")
for y, lab in ((12.0, "10 x wire dia."), (7.2, "6 x wire dia.")):
    ax.axhline(y, color=C.REF, lw=1.0, ls=(0, (4, 3))); ax.text(L.max(), y + 0.3, lab, fontsize=8.5, color=C.INK2, ha="right")
ax.plot(L, R, "-o", color=C.BLUE, lw=2, ms=6, mec=C.SURF, mew=1.5)
ax.set_ylim(0, 14)
axs[0].text(np.mean(WIN), axs[0].get_ylim()[1] * 0.97, "use this", ha="center", va="top", fontsize=9, color="#1d5fae")
fig.savefig("nod_v5a_cable_slack.png", facecolor=C.SURF)
print("saved")
