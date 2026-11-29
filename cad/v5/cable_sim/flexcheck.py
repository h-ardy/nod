import pickle, sys, numpy as np
def kappa(m, l0):
    X = m["X"]; e = np.diff(X, axis=0); a, b = e[:-1], e[1:]
    phi = np.arctan2(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0], np.sum(a * b, 1))
    return 2 * np.tan(phi / 2) / l0
for tag in sys.argv[1:]:
    for o in pickle.load(open(f"runs/{tag}.pkl", "rb")):
        r = o["rec"]; l0 = o["L"] / (len(r[0]["X"]) - 1)
        h = len(r) // 2
        K = np.array([kappa(m, l0) for m in r[h:]])          # second cycle
        dk = K.max(0) - K.min(0)
        j = np.argmax(dk)
        s_from_plug = (K.shape[1] - j) * l0
        print(f"{tag:5s} {o['name']:4s} L={o['L']:.0f}  R_static_min={1/np.abs(K).max():.1f}  R_flex={1/dk.max():.1f} at {s_from_plug:.0f} mm from plug  (kappa there {K[:, j].min():+.3f}..{K[:, j].max():+.3f})")
