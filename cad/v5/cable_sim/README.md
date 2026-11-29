# Screen cable simulation for Nod v5a

Quasi-static model of the 8-wire screen cable while the screen tilts. The bundle runs in the plane x = 8.25 (the middle of the barrel slot and the cradle opening) and touches the real v5a parts through signed-distance fields made from the CAD.

- `geom.py` builds the distance fields (`sdf_base.npz`, `sdf_pod.npz`) and the render meshes from `nod_v5.py`.
- `cable2d.py` is the solver. Discrete rod, 1 mm segments, clamped at both taped ends. Energy = bending (PVC insulation elastic, copper strands elastic-perfectly-plastic with a 1.3 N·mm plastic moment for the bundle) + stretch + gravity + contact. Each angle step is solved with L-BFGS, then the copper's set is updated. Plug force comes from the clamp reaction; torque on the screen is -dE/d(tilt).
- `cycle.py` runs cases: `python3 cycle.py <tag> name:L:tie_y:tie_z:tie_dir:E_pvc:plastic:set_angle ...` (example: `A50:23:52:-:180:25:1:50`). Results go to `runs/<tag>.pkl`.
- `flexcheck.py` reports the tightest bend and the largest bend swing.
- `video_sim.py` makes the filmed run, `render_cable.py` renders it in Blender, `compose.py` adds the live graphs and writes the MP4 and the still, `window_chart.py` draws the slack chart.

Inputs and where they come from:

| Input | Value | Source |
|---|---|---|
| Wire | UL1007 28 AWG, 1.20 mm outside, 7 strands of 0.127 mm, PVC | RS UL1007 28 AWG spec sheet |
| Copper | E 120 GPa, yield 69 MPa (annealed) | MakeItFrom, C10100 and C11000 OS050 |
| PVC insulation | 25 MPa, checked at 10 and 60 | not published; my estimate from typical wire-PVC hardness (Shore A 85 to 95 converts to roughly 13 to 44 MPa) |
| Weight | about 2.4 g/m per wire | AWC 28 AWG 7/36 PVC, 1.6 lb per 1000 ft |
| Plug | PH-type, friction lock only; a PH-compatible 8-pin part is rated 8.8 N min. pull-out after 30 cycles | JST PH page (lock); KONNRA KR2001 table |
| Bend radius guidance | not under 6 outside diameters; 10 for long-term | NASA workmanship standard (NASA-STD-8739.4); AS50881 via Lectromec |

Not modelled: friction between the wires and the walls, the wires sliding apart in the bundle, the bundle leaving the slot plane, and how the Waveshare plug really sits on its board (the plug end is placed at the bottom of the CAD's plug zone).

Paths: the scripts expect `nod_v5.py` one folder up. The Blender script also uses the `scene.py` render helpers from the earlier renders, and `compose.py` expects the fonts from the render setup; both are only needed to remake the video.
