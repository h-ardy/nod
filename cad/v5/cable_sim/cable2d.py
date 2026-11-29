"""Quasi-static cable sim for Nod v5a.

The 8-wire screen cable is modelled as one bundle running in the plane x = XC (the middle of the
barrel slot and the cradle opening). It is clamped at two ends:
  * pod end: where the bundle leaves the screen plug, pod-local (s = PLUG_S[0], d = 9.0), heading -s
  * base end: taped to the top of the battery at y = tie_y, heading -Y (toward the hinge)
Everything between is free and touches the real CAD through signed-distance fields sliced from
the v5 meshes (pod parts move with the hinge, base parts stay put).

Bending: insulation is elastic with a straight rest shape; the copper strands are
elastic-perfectly-plastic (annealed copper yields at about 69 MPa, so any tight bend sets them).
Each step: rotate the pod a little, minimise total energy (bending + stretch + gravity + contact)
with L-BFGS, then update the copper's plastic set.
"""
import sys, os, json, math, numpy as np
from scipy import ndimage, optimize
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__))))
import nod_v5 as n

HERE = os.path.dirname(os.path.abspath(__file__))
XC = 0.5 * (n.WIRE_X[0] + n.WIRE_X[1])          # 8.25, slot centre

# ------------------------------------------------------------------ wire data (sources in README)
WIRE_OD = 1.20            # UL1007 28 AWG, RS spec sheet
STRAND_D, STRANDS = 0.127, 7
N_WIRES = 8
E_CU, SY_CU = 120000.0, 69.0          # annealed copper, N/mm^2
INS_ID = 0.38
I_STRAND = math.pi * STRAND_D ** 4 / 64
EI_CU = N_WIRES * STRANDS * E_CU * I_STRAND               # strands free to slide: ~86 N mm^2
MP_CU = N_WIRES * STRANDS * SY_CU * STRAND_D ** 3 / 6     # fully plastic moment: ~1.3 N mm
I_INS = math.pi * (WIRE_OD ** 4 - INS_ID ** 4) / 64
Q = N_WIRES * 2.38e-3 * 9.81e-3                           # N per mm (UL1007 28 AWG ~2.4 g/m)
R_C = 1.6                 # bundle contact radius (8 wires gathered into a loose oval, ~4.6 x 2.3)
EA = 2.0e4                # axial penalty (real EA is higher; keeps strain < 1e-4 at 1 N)
K_C = 400.0               # contact penalty, N/mm per mm of cable


def ei_ins(e_pvc):
    return N_WIRES * e_pvc * I_INS


# ------------------------------------------------------------------ SDF slices in the cable plane
def _slice(path, x):
    G = np.load(path)
    sdf, org, p = G["sdf"], G["origin"], float(G["pitch"])
    fi = (x - org[0]) / p
    i0 = int(math.floor(fi)); w = fi - i0
    s2 = (1 - w) * sdf[i0] + w * sdf[i0 + 1]
    gy, gz = np.gradient(s2, p)
    return dict(s=s2.astype(np.float64), gy=gy, gz=gz, o=(org[1], org[2]), p=p)


class Field:
    def __init__(self, path, x):
        self.f = _slice(path, x)

    def __call__(self, yz):
        f = self.f
        cy = (yz[:, 0] - f["o"][0]) / f["p"]
        cz = (yz[:, 1] - f["o"][1]) / f["p"]
        c = np.vstack([cy, cz])
        d = ndimage.map_coordinates(f["s"], c, order=1, mode="nearest")
        gy = ndimage.map_coordinates(f["gy"], c, order=1, mode="nearest")
        gz = ndimage.map_coordinates(f["gz"], c, order=1, mode="nearest")
        # outside the grid: treat as free space
        out = (cy < 0) | (cz < 0) | (cy > f["s"].shape[0] - 1) | (cz > f["s"].shape[1] - 1)
        d[out] = 10.0; gy[out] = 0; gz[out] = 0
        return d, np.stack([gy, gz], 1)


VARIANT = os.environ.get("NOD_VARIANT", "a")
if VARIANT == "b":
    XC = 11.4                                   # bundle beside the battery, against the lid-side wall
    BASE = Field(os.path.join(HERE, "sdf_base_b.npz"), XC)
    POD = Field(os.path.join(HERE, "sdf_pod_b.npz"), XC)
else:
    BASE = Field(os.path.join(HERE, "sdf_base.npz"), XC)
    POD = Field(os.path.join(HERE, "sdf_pod.npz"), XC)


# ------------------------------------------------------------------ pod transform in the YZ plane
def rot(t):
    a = math.radians(90 - t)
    return np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])


def pod2world(sz, t):
    """pod-local (s, z=-d) -> world (Y, Z)"""
    q = np.atleast_2d(sz) - np.array([n.A, -(n.POD_T - n.A)])
    return q @ rot(t).T + np.array([n.Y_AX, n.Z_AX])


def world2pod(yz, t):
    q = np.atleast_2d(yz) - np.array([n.Y_AX, n.Z_AX])
    return q @ rot(t) + np.array([n.A, -(n.POD_T - n.A)])


ANCHOR_S, ANCHOR_D = n.PLUG_S[0], 9.0


# ------------------------------------------------------------------ the rod
class Cable:
    def __init__(self, L, tie=(52.0, None, 180.0), e_pvc=25.0, plastic=True, seg=1.0, ei_cu_override=None):
        self.L = L
        self.N = int(round(L / seg)) + 1
        self.l0 = L / (self.N - 1)
        ty, tz, ta = tie
        if tz is None:
            tz = n.WALL + n.BAT_T + R_C + 0.05          # lying on the battery
        self.tie = np.array([ty, tz])
        self.tie_dir = np.array([math.cos(math.radians(ta)), math.sin(math.radians(ta))])
        self.EIi = ei_ins(e_pvc)
        self.EIc = EI_CU if ei_cu_override is None else ei_cu_override
        self.plastic = plastic
        self.phip = np.zeros(self.N - 2)
        self.t = 30.0

    # clamped nodes
    def ends(self, t):
        l0 = self.l0
        b0 = self.tie
        b1 = self.tie + l0 * self.tie_dir
        a1 = pod2world([ANCHOR_S, -ANCHOR_D], t)[0]
        a0 = pod2world([ANCHOR_S - l0, -ANCHOR_D], t)[0]
        return b0, b1, a0, a1

    def assemble(self, free, t):
        b0, b1, a0, a1 = self.ends(t)
        return np.vstack([b0, b1, free.reshape(-1, 2), a0, a1])

    # energy and gradient over all nodes
    def energy_full(self, X, t, want_grad=True, parts=False):
        l0, N = self.l0, self.N
        e = X[1:] - X[:-1]
        l = np.linalg.norm(e, axis=1)
        G = np.zeros_like(X)
        # stretch
        ks = EA / l0
        Es = 0.5 * ks * np.sum((l - l0) ** 2)
        ge = (ks * (l - l0) / l)[:, None] * e
        # bending
        a, b = e[:-1], e[1:]
        cr = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
        dt = np.sum(a * b, 1)
        phi = np.arctan2(cr, dt)
        kb_i, kb_c = self.EIi / l0, self.EIc / l0
        Eb = 0.5 * kb_i * np.sum(phi ** 2) + 0.5 * kb_c * np.sum((phi - self.phip) ** 2)
        m = kb_i * phi + kb_c * (phi - self.phip)
        la2 = np.sum(a * a, 1)[:, None]; lb2 = np.sum(b * b, 1)[:, None]
        dphi_db = np.stack([-b[:, 1], b[:, 0]], 1) / lb2
        dphi_da = np.stack([a[:, 1], -a[:, 0]], 1) / la2
        ge[:-1] += m[:, None] * dphi_da
        ge[1:] += m[:, None] * dphi_db
        G[1:] += ge; G[:-1] -= ge
        # gravity
        Eg = Q * l0 * np.sum(X[:, 1])
        G[:, 1] += Q * l0
        # contact at nodes and edge midpoints
        P = np.vstack([X, 0.5 * (X[1:] + X[:-1])])
        w = np.concatenate([np.full(N, 0.5 * l0), np.full(N - 1, 0.5 * l0)])
        db, gb = BASE(P)
        R = rot(t)
        dp, gp_l = POD(world2pod(P, t))
        gp = gp_l @ R.T
        pb = np.clip(R_C - db, 0, None); pp = np.clip(R_C - dp, 0, None)
        Ec = 0.5 * K_C * np.sum(w * (pb ** 2 + pp ** 2))
        gP = -(K_C * w * pb)[:, None] * gb - (K_C * w * pp)[:, None] * gp
        G += gP[:N]
        G[1:] += 0.5 * gP[N:]; G[:-1] += 0.5 * gP[N:]
        E = Es + Eb + Eg + Ec
        if parts:
            return dict(E=E, Es=Es, Eb=Eb, Eg=Eg, Ec=Ec, phi=phi, m=m, l=l, pb=pb, pp=pp,
                        fb=(K_C * w * pb), fp=(K_C * w * pp), G=G, P=P, gb=gb, gp=gp)
        return E, G

    def solve(self, free0, t, iters=4000):
        def f(z):
            X = self.assemble(z, t)
            E, G = self.energy_full(X, t)
            return E, G[2:-2].ravel()
        r = optimize.minimize(f, free0.ravel(), jac=True, method="L-BFGS-B",
                              options=dict(maxiter=iters, maxcor=30, ftol=1e-14, gtol=1e-7))
        return r.x.reshape(-1, 2), r

    def return_map(self, X):
        """Copper strands yield: cap their moment at MP_CU by moving the plastic set."""
        if not self.plastic:
            return 0.0
        e = X[1:] - X[:-1]
        a, b = e[:-1], e[1:]
        phi = np.arctan2(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0], np.sum(a * b, 1))
        mc = self.EIc / self.l0 * (phi - self.phip)
        over = np.abs(mc) > MP_CU
        cap = phi - np.sign(mc) * MP_CU * self.l0 / self.EIc
        d = np.max(np.abs(cap[over] - self.phip[over])) if over.any() else 0.0
        self.phip = np.where(over, cap, self.phip)
        return d

    def step(self, free, t, sub=3):
        free, r = self.solve(free, t)
        for _ in range(sub):
            d = self.return_map(self.assemble(free, t))
            if d < 1e-4:
                break
            free, r = self.solve(free, t)
        self.t = t
        return free, r

    # ---------------------------------------------------------- measurements at equilibrium
    def measure(self, free, t):
        X = self.assemble(free, t)
        P = self.energy_full(X, t, parts=True)
        G = P["G"]
        l0 = self.l0
        # force the cable puts on the plug (pod clamp) and on the tape (base clamp)
        F_plug = -(G[-2] + G[-1])
        F_tie = -(G[0] + G[1])
        a1 = X[-1]
        r_ = X[-2] - a1; f_ = -G[-2]; M_plug = float(r_[0] * f_[1] - r_[1] * f_[0])           # moment about the plug exit point
        axis_dir = X[-1] - X[-2]; axis_dir /= np.linalg.norm(axis_dir)
        pull = -float(np.dot(F_plug, axis_dir))                 # + = pulling the plug out of the pod
        # torque on the pod about the hinge axis: -dE/dt with the cable held still
        h = 0.02
        z = free.copy()
        Ep = self.energy_full(self.assemble(z, t + h), t + h, want_grad=False)[0]
        Em = self.energy_full(self.assemble(z, t - h), t - h, want_grad=False)[0]
        tau = -(Ep - Em) / (2 * math.radians(h))
        # tension along the cable (axial force in each segment)
        T = EA / l0 * (P["l"] - l0)
        # bend radius at each joint (centreline)
        phi = P["phi"]
        with np.errstate(divide="ignore"):
            Rb = l0 / (2 * np.tan(np.abs(phi) / 2))
        Rs = np.convolve(Rb, np.ones(3) / 3, mode="same")
        # contact: penetration and total contact load against base and pod
        Nn = self.N
        pen = max(P["pb"].max(), P["pp"].max())
        both = (P["pb"] > 0.02) & (P["pp"] > 0.02)               # squeezed between pod and base
        pinch = float(np.max(np.minimum(P["pb"], P["pp"]))) if both.any() else 0.0
        Fc_base = float(P["fb"].sum()); Fc_pod = float(P["fp"].sum())
        # bending moment in the bundle at each joint, N mm
        m = P["m"]
        return dict(t=t, X=X, F_plug=F_plug, F_plug_mag=float(np.linalg.norm(F_plug)), pull=pull,
                    M_plug=M_plug, F_tie=F_tie, F_tie_mag=float(np.linalg.norm(F_tie)), tau=tau,
                    T=T, Tmax=float(T.max()), Tmin=float(T.min()), Rb=Rb, Rmin=float(np.nanmin(Rs[1:-1])),
                    pen=float(pen), pinch=pinch, Fc_base=Fc_base, Fc_pod=Fc_pod, m=m,
                    phip=self.phip.copy())


# ------------------------------------------------------------------ initial routing at t0
def hermite(p0, d0, p1, d1, k0, k1, n_pts=400):
    s = np.linspace(0, 1, n_pts)[:, None]
    h00 = 2 * s ** 3 - 3 * s ** 2 + 1; h10 = s ** 3 - 2 * s ** 2 + s
    h01 = -2 * s ** 3 + 3 * s ** 2; h11 = s ** 3 - s ** 2
    return h00 * p0 + h10 * k0 * d0 + h01 * p1 + h11 * k1 * d1


def resample(P, Npts):
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(seg)])
    u = np.linspace(0, s[-1], Npts)
    return np.stack([np.interp(u, s, P[:, 0]), np.interp(u, s, P[:, 1])], 1), s[-1]


def initial_path(cab, t0=30.0):
    """Route by hand: from the tape, forward along the battery, up through the cradle opening and the
    barrel slot, up to the plug. Hermite curve between the two clamped ends, stretched to length L."""
    b0, b1, a0, a1 = cab.ends(t0)
    d0 = cab.tie_dir
    up = (a1 - a0) / np.linalg.norm(a1 - a0)
    best = None
    for k0 in np.linspace(2, 80, 157):
        for k1 in (0.6, 0.8, 1.0, 1.2, 1.5):
            P = hermite(b1, d0, a0, up, k0, k1 * k0)
            Ltot = np.sum(np.linalg.norm(np.diff(P, axis=0), axis=1)) + 2 * cab.l0
            err = abs(Ltot - cab.L)
            if best is None or err < best[0]:
                best = (err, k0, k1, P)
    P = best[3]
    pts, _ = resample(P, cab.N - 2)
    return pts[1:-1], best


def shortest_length(t0=30.0, tie_y=52.0):
    """Shortest free length that can be routed at t0 without the cable pulling (bisect on L)."""
    lo, hi = 15.0, 80.0
    return lo, hi


def route(cab, t0=30.0, ramp=24, verbose=False):
    """Assemble at t0: lay a smooth short path, then feed cable in (elastic, as if pushed by hand)
    until the free length is L. Then the copper takes that shape as its set."""
    b0, b1, a0, a1 = cab.ends(t0)
    up = (a1 - a0) / np.linalg.norm(a1 - a0)
    chord = np.linalg.norm(a0 - b1)
    P = hermite(b1, cab.tie_dir, a0, up, 0.9 * chord, 0.9 * chord)
    L_target = cab.L
    L1 = np.sum(np.linalg.norm(np.diff(P, axis=0), axis=1)) + 2 * (L_target / (cab.N - 1))
    pts, _ = resample(P, cab.N - 2)
    free = pts[1:-1]
    plastic = cab.plastic
    cab.plastic = False
    for i in range(ramp + 1):
        Lc = L1 + (L_target - L1) * i / ramp
        cab.l0 = Lc / (cab.N - 1)
        free, r = cab.solve(free, t0)
        if verbose:
            print(f"  feed L={Lc:.1f} E={r.fun:.4f} it={r.nit}")
    cab.l0 = L_target / (cab.N - 1)
    cab.plastic = plastic
    free, r = cab.solve(free, t0)
    if plastic:
        X = cab.assemble(free, t0)
        e = X[1:] - X[:-1]
        a, b = e[:-1], e[1:]
        cab.phip = np.arctan2(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0], np.sum(a * b, 1))
        free, r = cab.solve(free, t0)
    return free, L1
