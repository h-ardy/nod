"""Final run for the video: v5a CAD, cable taped to the battery 12.45 mm behind the pivot,
23 mm free, set at the 50 deg stop (snug, then 1 mm back). One break-in cycle, then the filmed cycle."""
import numpy as np, pickle, time
from cable2d import *
FPS = 24
STEP = 1.0 / 3.0                     # degrees per frame while moving (8 deg/s)
L, TIE = 23.0, (52.0, None, 180.0)

def ramp(a, b):
    k = int(round(abs(b - a) / STEP))
    return list(np.linspace(a, b, k + 1)[1:])

t0 = time.time()
cab = Cable(L, tie=TIE, e_pvc=25.0, plastic=True)
free, _ = route(cab, 50.0)
for t in ramp(50, 30) + ramp(30, 15) + ramp(15, 50) + ramp(50, 30):      # break-in
    free, _ = cab.step(free, float(t))
print("break-in", round(time.time() - t0), "s")
plan = [30.0] * 14 + ramp(30, 15) + [15.0] * 10 + ramp(15, 50) + [50.0] * 10 + ramp(50, 30) + [30.0] * 16
frames, last = [], None
for t in plan:
    if t != last:
        free, _ = cab.step(free, float(t))
        M = cab.measure(free, float(t)); M["phip"] = M["phip"]; last = t
    frames.append(dict(M))
print("frames", len(frames), round(time.time() - t0), "s")
pickle.dump(dict(frames=frames, L=L, tie=TIE, l0=cab.l0, fps=FPS, XC=XC), open("runs/video.pkl", "wb"))
