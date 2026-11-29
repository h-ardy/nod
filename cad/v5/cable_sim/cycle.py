import numpy as np, sys, os, json, time, pickle
from multiprocessing import Pool
from cable2d import *

def schedule(step=0.5, cycles=2, t0=30.0):
    seq = [t0]
    if t0 != 30.0:
        k = int(round(abs(30 - t0) / step))
        seq += list(np.linspace(t0, 30, k + 1)[1:])
    for _ in range(cycles):
        for a, b in ((30, 15), (15, 50), (50, 30)):
            k = int(round(abs(b - a) / step))
            seq += list(np.linspace(a, b, k + 1)[1:])
    return np.array(seq)

def run(case):
    name, L, tie, e_pvc, plastic, ei_cu, step, cycles = case[:8]
    ta = case[8] if len(case) > 8 else 30.0
    t0 = time.time()
    cab = Cable(L, tie=tie, e_pvc=e_pvc, plastic=plastic, ei_cu_override=ei_cu)
    free, L1 = route(cab, ta)
    cab.t = ta
    rec = []
    for i, t in enumerate(schedule(step, cycles, ta)):
        if i > 0:
            free, r = cab.step(free, float(t))
        M = cab.measure(free, float(t))
        M.pop("phip"); rec.append(M)
    out = dict(name=name, L=L, tie=tie, e_pvc=e_pvc, plastic=plastic, ei_cu=ei_cu, rec=rec, secs=time.time() - t0)
    return out

def summary(o):
    r = o["rec"]
    f = lambda k: np.array([m[k] for m in r])
    return dict(name=o["name"], L=o["L"], plug_max=f("F_plug_mag").max(), pull_max=f("pull").max(),
                tau_min=f("tau").min(), tau_max=f("tau").max(), Rmin=f("Rmin").min(), pen=f("pen").max(),
                pinch=f("pinch").max(), Tmax=f("Tmax").max(), secs=o["secs"])

if __name__ == "__main__":
    tag = sys.argv[1]
    cases = []
    for spec in sys.argv[2:]:
        f = spec.split(":")
        nm, L, ty, tz, ta, e, pl = f[:7]
        t_as = float(f[7]) if len(f) > 7 else 30.0
        cases.append((nm, float(L), (float(ty), None if tz == "-" else float(tz), float(ta)), float(e), pl in ("1",), None, 0.5, 2, t_as))
    with Pool(int(os.environ.get("NPROC", "2"))) as p:
        outs = p.map(run, cases)
    os.makedirs("runs", exist_ok=True)
    pickle.dump(outs, open(f"runs/{tag}.pkl", "wb"))
    for o in outs:
        s = summary(o)
        print("{name:5s} L={L:4.0f} plug_max={plug_max:.2f}N pull_max={pull_max:+.2f}N tau=[{tau_min:+.1f},{tau_max:+.1f}]Nmm Rmin={Rmin:.1f} pen={pen:.2f} pinch={pinch:.2f} {secs:.0f}s".format(**s))
