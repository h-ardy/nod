"""Collision geometry for the cable sim: signed distance grids built from the real v5 meshes.
Base parts in world coords; pod parts in pod-local coords (the frame make_pod() builds in)."""
import sys, os, time, numpy as np, trimesh, cadquery as cq
from scipy import ndimage
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__))))
import nod_v5 as n

HERE = os.path.dirname(os.path.abspath(__file__))

def to_mesh(shape, tol=0.03):
    p = "/tmp/_g.stl"
    cq.exporters.export(shape, p, tolerance=tol, angularTolerance=0.1)
    m = trimesh.load(p); m.merge_vertices(); return m

def occupancy(meshes, lo, hi, pitch):
    """Inside/outside by casting rays along +Z through every (x, y) column and filling between hit pairs."""
    xs = np.arange(lo[0], hi[0] + 1e-9, pitch) + 0.0137
    ys = np.arange(lo[1], hi[1] + 1e-9, pitch) + 0.0211
    zs = np.arange(lo[2], hi[2] + 1e-9, pitch)
    occ = np.zeros((len(xs), len(ys), len(zs)), bool)
    X, Y = np.meshgrid(xs, ys, indexing="ij")
    org = np.stack([X.ravel(), Y.ravel(), np.full(X.size, lo[2] - 5.0)], 1)
    dirs = np.tile([0, 0, 1.0], (len(org), 1))
    for m in meshes:
        bb = m.bounds
        sel = np.where((org[:, 0] >= bb[0, 0] - 0.1) & (org[:, 0] <= bb[1, 0] + 0.1) &
                       (org[:, 1] >= bb[0, 1] - 0.1) & (org[:, 1] <= bb[1, 1] + 0.1))[0]
        if len(sel) == 0:
            continue
        loc, ir, _ = m.ray.intersects_location(org[sel], dirs[sel], multiple_hits=True)
        hits = {}
        for (px, py, pz), r in zip(loc, ir):
            hits.setdefault(r, []).append(pz)
        for r, zl in hits.items():
            zl = np.sort(np.array(zl))
            # drop near-duplicates (edge hits)
            keep = [zl[0]]
            for z in zl[1:]:
                if z - keep[-1] > 1e-4:
                    keep.append(z)
            zl = np.array(keep)
            if len(zl) % 2:
                zl = zl[:-1]
            k = sel[r]
            i, j = np.unravel_index(k, X.shape)
            for a, b in zip(zl[0::2], zl[1::2]):
                occ[i, j, (zs >= a) & (zs <= b)] = True
    return occ, (xs[0], ys[0], zs[0]), pitch

def sdf_grid(occ, origin, pitch):
    din = ndimage.distance_transform_edt(occ) * pitch
    dout = ndimage.distance_transform_edt(~occ) * pitch
    sdf = dout - din - 0.5 * pitch * (occ.astype(float) * 2 - 1) * 0   # voxel-centre distance
    sdf = np.where(occ, -din + 0.5 * pitch, dout - 0.5 * pitch)
    gx, gy, gz = np.gradient(sdf, pitch)
    return dict(sdf=sdf.astype(np.float32), g=np.stack([gx, gy, gz]).astype(np.float32),
                origin=np.array(origin), pitch=pitch)

if __name__ == "__main__":
    t0 = time.time()
    bp = n.base_parts()
    base_shapes = [n.make_shell(), n.make_lid(), n.make_shoe()] + [bp[k] for k in bp if any(s in k for s in (
        "battery", "switch", "xiao", "header", "dupont", "usb-c", "spring"))]
    base_m = [to_mesh(s) for s in base_shapes]
    print("base meshes", len(base_m), f"{time.time()-t0:.0f}s")
    occ, org, p = occupancy(base_m, (-15.5, 18.0, 0.0), (15.5, 80.0, 46.0), 0.3)
    print("base occ", occ.shape, occ.mean().round(3), f"{time.time()-t0:.0f}s")
    G = sdf_grid(occ, org, p); np.savez_compressed(os.path.join(HERE, "sdf_base.npz"), **G)
    pp = n.pod_parts()
    pod_m = [to_mesh(n.make_pod()), to_mesh(n.make_cover()), to_mesh(pp["screen glass + board"])]
    occ2, org2, p2 = occupancy(pod_m, (-15.5, -3.0, -16.0), (15.5, 52.0, 2.0), 0.3)
    print("pod occ", occ2.shape, occ2.mean().round(3), f"{time.time()-t0:.0f}s")
    G2 = sdf_grid(occ2, org2, p2); np.savez_compressed(os.path.join(HERE, "sdf_pod.npz"), **G2)
    # meshes for rendering: pod parts with the hinge axis at the origin
    os.makedirs(os.path.join(HERE, "mesh"), exist_ok=True)
    off = (0, -n.A, n.POD_T - n.A)
    cut = n.box(12.6, 40, -10, 80, -40, 40)
    for nm, sh in (("pod", n.make_pod()), ("pod_cut", n.make_pod().cut(cut)), ("cover", n.make_cover()),
                   ("cover_cut", n.make_cover().cut(cut)), ("screen", pp["screen glass + board"])):
        to_mesh(sh.translate(off), 0.01).export(os.path.join(HERE, "mesh", nm + ".stl"))
    for nm, sh in (("shell", n.make_shell()), ("lid", n.make_lid()), ("shoe", n.make_shoe()), ("keycap", n.make_keycap())):
        to_mesh(sh, 0.01).export(os.path.join(HERE, "mesh", nm + ".stl"))
    for k, v in bp.items():
        if any(s in k for s in ("bend", "solder")):
            continue
        to_mesh(v).export(os.path.join(HERE, "mesh", "bp_" + k.replace(" ", "_").replace("+", "and").replace("(", "").replace(")", "") + ".stl"))
    print("done", f"{time.time()-t0:.0f}s")
