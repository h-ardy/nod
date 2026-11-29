"""SDFs for the v5b test: cable slot moved to the lid side so the bundle drops beside the battery."""
import sys, os, numpy as np
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__))))
import nod_v5 as n
from geom import to_mesh, occupancy, sdf_grid, HERE
POD_X = (6.0, n.POD_IN_W / 2)          # slot in the barrel, up to the pod's inside wall
BASE_X = (6.0, n.XI + 0.01)            # cradle opening, out to the lid
n.WIRE_X = POD_X
pod = n.make_pod()
n.WIRE_X = BASE_X
shell = n.make_shell()
n.WIRE_X = POD_X
bp = n.base_parts()
bat = n.box(-9.8, 9.8, n.BAT_Y0, n.BAT_Y0 + n.BAT_L, n.WALL, n.WALL + 5.2)   # real cell, 36 x 19.6 x 5.2
shapes = [shell, n.make_lid(), n.make_shoe(), bat] + [bp[k] for k in bp if any(s in k for s in (
    "switch", "xiao", "header", "dupont", "usb-c", "spring"))]
occ, org, p = occupancy([to_mesh(s) for s in shapes], (-15.5, 18.0, 0.0), (15.5, 80.0, 46.0), 0.3)
np.savez_compressed(os.path.join(HERE, "sdf_base_b.npz"), **sdf_grid(occ, org, p))
pp = n.pod_parts()
occ2, org2, p2 = occupancy([to_mesh(pod), to_mesh(n.make_cover()), to_mesh(pp["screen glass + board"])],
                           (-15.5, -3.0, -16.0), (15.5, 52.0, 2.0), 0.3)
np.savez_compressed(os.path.join(HERE, "sdf_pod_b.npz"), **sdf_grid(occ2, org2, p2))
os.makedirs(os.path.join(HERE, "mesh_b"), exist_ok=True)
off = (0, -n.A, n.POD_T - n.A)
cut = n.box(12.6, 40, -10, 80, -40, 40)
to_mesh(pod.translate(off), 0.01).export(os.path.join(HERE, "mesh_b", "pod.stl"))
to_mesh(pod.cut(cut).translate(off), 0.01).export(os.path.join(HERE, "mesh_b", "pod_cut.stl"))
to_mesh(shell, 0.01).export(os.path.join(HERE, "mesh_b", "shell.stl"))
print("ok")
