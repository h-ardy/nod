"""Blender: film the v5a hinge with the simulated screen cable.
usage: blender -b -P render_cable.py -- <video.pkl> <outdir> <f0> <f1> <w> <h> <samples>
The lid is left off and the pod's lid-side wall is cut away so the cable shows."""
import sys, os, math, pickle
sys.path.insert(0, "/home/claude/render")
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__))))
import bpy, numpy as np
import scene as S
import nod_v5 as n

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
PKL, OUT, F0, F1, RW, RH, SAMP = argv[0], argv[1], int(argv[2]), int(argv[3]), int(argv[4]), int(argv[5]), int(argv[6])
D = pickle.load(open(PKL, "rb"))
FR, XC = D["frames"], D["XC"]
MESH = "/home/claude/v5/cable/mesh"
MM = 0.001
os.makedirs(OUT, exist_ok=True)

SHELL, POD, COVER, CAP = (0.075, 0.077, 0.085), (0.075, 0.077, 0.085), (0.10, 0.103, 0.115), (0.80, 0.40, 0.27)


def mat(name, rgb, rough=0.5, metal=0.0, alpha=1.0, trans=0.0):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if trans:
        b.inputs["Transmission Weight"].default_value = trans
    return m


def load(path, rgb, rough=0.5, metal=0.0, parent=None, smooth=True):
    bpy.ops.wm.stl_import(filepath=path)
    o = bpy.context.selected_objects[0]
    o.scale = (MM, MM, MM)
    o.data.materials.append(mat(os.path.basename(path), rgb, rough, metal))
    if smooth:
        bpy.ops.object.shade_auto_smooth(angle=math.radians(35))
    if parent is not None:
        o.parent = parent
    return o


S.reset()
load(f"{MESH}/shell_cut.stl", SHELL, 0.55)
load(f"{MESH}/keycap.stl", CAP, 0.42)
load(f"{MESH}/shoe.stl", CAP, 0.5, smooth=False)
for k, c in (("battery", (0.55, 0.57, 0.60)), ("xiao_board", (0.06, 0.07, 0.07)), ("xiao_shield_and_parts", (0.8, 0.8, 0.82)),
             ("xiao_usb-c", (0.8, 0.8, 0.82)), ("header_spacer_L", (0.05, 0.05, 0.05)), ("header_spacer_R", (0.05, 0.05, 0.05)),
             ("dupont_plugs_L", (0.05, 0.05, 0.06)), ("dupont_plugs_R", (0.05, 0.05, 0.06)), ("switch_top", (0.12, 0.12, 0.13)),
             ("switch_body", (0.12, 0.12, 0.13)), ("spring_installed", (0.75, 0.75, 0.78))):
    load(f"{MESH}/bp_{k}.stl", c, 0.4, 0.6 if "spring" in k else 0.0, smooth=False)

# pod: everything below this empty is in pod-local mm with the hinge axis at the origin
root = bpy.data.objects.new("podroot", None)
bpy.context.scene.collection.objects.link(root)
root.location = (0, n.Y_AX * MM, n.Z_AX * MM)
load(f"{MESH}/pod_cut.stl", POD, 0.55, parent=root)
load(f"{MESH}/cover_cut.stl", COVER, 0.55, parent=root)
load(f"{MESH}/screen_cut.stl", (0.03, 0.12, 0.07), 0.45, parent=root, smooth=False)


def pod_box(name, x0, x1, s0, s1, d0, d1, rgb, rough=0.5):
    """box in pod-local coords (x, s, depth) under the pod root"""
    oy, oz = -n.A, n.POD_T - n.A
    bpy.ops.mesh.primitive_cube_add(size=1)
    o = bpy.context.object; o.name = name
    o.scale = ((x1 - x0) * MM, (s1 - s0) * MM, (d1 - d0) * MM)
    o.location = ((x0 + x1) / 2 * MM, ((s0 + s1) / 2 + oy) * MM, (-(d0 + d1) / 2 + oz) * MM)
    o.data.materials.append(mat(name, rgb, rough))
    o.parent = root
    return o


# PH plug housing on the back of the screen board (generic placement inside the plug zone)
HOUS = dict(x0=-8.9, x1=8.9, s0=15.5, s1=20.0, d0=n.POD_FRONT + n.MOD_T, d1=n.POD_FRONT + n.MOD_T + 5.6)
pod_box("ph_housing", HOUS["x0"], HOUS["x1"], HOUS["s0"], HOUS["s1"], HOUS["d0"], HOUS["d1"], (0.92, 0.90, 0.84), 0.6)

# ------------------------------------------------------------------ wires
COL = [(0.02, 0.02, 0.02), (0.75, 0.05, 0.04), (0.95, 0.62, 0.05), (0.92, 0.85, 0.10),
       (0.10, 0.55, 0.20), (0.08, 0.30, 0.75), (0.85, 0.85, 0.85), (0.50, 0.50, 0.52)]
WR = 0.58
RING = 1.35
PITCH = 70.0
wire_mats = [mat(f"wire{k}", c, 0.38) for k, c in enumerate(COL)]


def pod2world3(x, s, d, t):
    u, v = s - n.A, d - (n.POD_T - n.A)
    a = math.radians(t)
    return np.array([x, n.Y_AX + u * math.sin(a) + v * math.cos(a), n.Z_AX + u * math.cos(a) - v * math.sin(a)])


def offsets(P3):
    """ring of 7 round one centre wire, twisted slowly along the path"""
    T = np.gradient(P3, axis=0)
    T /= np.linalg.norm(T, axis=1)[:, None]
    ex = np.array([1.0, 0, 0])
    N = np.cross(ex, T)
    N /= np.maximum(np.linalg.norm(N, axis=1)[:, None], 1e-9)
    B = np.cross(T, N)
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P3, axis=0), axis=1))])
    out = [P3.copy()]
    for k in range(7):
        th = 2 * math.pi * k / 7 + 2 * math.pi * s / PITCH
        out.append(P3 + RING * (np.cos(th)[:, None] * B + np.sin(th)[:, None] * N))
    return out, s


# fixed routes: the bundle's path past both taped ends
dz_plug = n.PLUG_Z1
py0 = n.XIAO_Y0 + n.PIN_END - n.PIN_PITCH / 2
PINS = [(+n.PIN_ROW_X, py0 + n.PIN_PITCH * (0.5 + k)) for k in (0, 1, 2, 3)] + \
       [(-n.PIN_ROW_X, py0 + n.PIN_PITCH * (0.5 + k)) for k in (0, 1, 2, 3)]


def bundle_path(X, t):
    """centreline in world mm: XIAO side (fixed) + simulated span + pod side up to the plug"""
    tie = X[0]
    back = [np.array([XC, tie[0] + d, tie[1]]) for d in (6.0, 4.0, 2.0)]
    sim = [np.array([XC, y, z]) for y, z in X]
    up = [pod2world3(XC, n.PLUG_S[0] + d, 9.0, t) for d in (1.0, 2.0, 3.0, 4.0)]
    return np.array(back + sim + up)


def wire_points(X, t):
    P3 = bundle_path(X, t)
    offs, s = offsets(P3)
    wires = []
    for k in range(8):
        w = offs[k]
        # XIAO end: from the bundle start, rise behind the battery and land on a header pin
        x_p, y_p = PINS[k]
        start = w[0]
        tail = [np.array([x_p, y_p, dz_plug + 0.3]),
                np.array([x_p, y_p - 0.8, dz_plug + 3.2]),
                np.array([0.5 * (start[0] + x_p), n.XIAO_Y0 + 0.2, 23.0]),
                np.array([start[0], n.BAT_Y0 + n.BAT_L + 0.6, 15.0]),
                np.array([start[0], start[1] + 1.6, start[2] + 0.4])]
        # plug end: fan out to the housing pins, pod-local, then to world
        xk = -7.0 + 2.0 * k
        fan = [pod2world3(XC + (xk - XC) * f, n.PLUG_S[0] + 4.6 + 1.6 * f, 9.0, t) + 0 for f in (0.25, 0.6, 1.0)]
        fan.append(pod2world3(xk, HOUS["s0"] + 0.2, 9.0, t))
        wires.append(np.vstack(tail + [w] + [np.array(fan)]) if False else np.vstack([np.array(tail), w, np.array(fan)]))
    return wires


curves = []
for k in range(8):
    cd = bpy.data.curves.new(f"wire{k}", "CURVE")
    cd.dimensions = "3D"; cd.bevel_depth = WR * MM; cd.bevel_resolution = 3
    cd.use_fill_caps = True
    sp = cd.splines.new("NURBS")
    sp.order_u = 3; sp.use_endpoint_u = True
    ob = bpy.data.objects.new(f"wire{k}", cd)
    ob.data.materials.append(wire_mats[k])
    bpy.context.scene.collection.objects.link(ob)
    curves.append(cd)


def set_wires(X, t):
    for cd, W in zip(curves, wire_points(X, t)):
        sp = cd.splines[0]
        if len(sp.points) != len(W):
            sp.points.add(len(W) - len(sp.points))
        for p, q in zip(sp.points, W):
            p.co = (q[0] * MM, q[1] * MM, q[2] * MM, 1.0)


# tape: strain relief under the plug (moves with the pod) and the battery tape (fixed)
KAPTON = (0.85, 0.45, 0.06)
pod_box("tape_plug", XC - 2.6, XC + 2.6, n.PLUG_S[0] + 0.6, n.PLUG_S[0] + 3.6, 6.9, 11.85, KAPTON, 0.3)
tie = FR[0]["X"][0]
bpy.ops.mesh.primitive_cube_add(size=1)
tp = bpy.context.object
tp.scale = (6.0 * MM, 4.0 * MM, 4.0 * MM)
tp.location = (XC * MM, (tie[0] + 3.0) * MM, (n.WALL + n.BAT_T + 1.7) * MM)
tp.data.materials.append(mat("tape_bat", KAPTON, 0.3))

# ------------------------------------------------------------------ stage
S.world((0.86, 0.85, 0.83), 0.12)
wt = bpy.context.scene.world.node_tree; bg = wt.nodes["Background"]
bc = wt.nodes.new("ShaderNodeBackground"); bc.inputs["Color"].default_value = (0.30, 0.29, 0.28, 1); bc.inputs["Strength"].default_value = 3.0
lp = wt.nodes.new("ShaderNodeLightPath"); mx = wt.nodes.new("ShaderNodeMixShader")
wt.links.new(lp.outputs["Is Camera Ray"], mx.inputs[0]); wt.links.new(bg.outputs[0], mx.inputs[1]); wt.links.new(bc.outputs[0], mx.inputs[2])
wt.links.new(mx.outputs[0], wt.nodes["World Output"].inputs[0])
bpy.ops.mesh.primitive_plane_add(size=60.0, location=(0, 0.04, 0))
bpy.context.object.data.materials.append(mat("floor", (0.86, 0.84, 0.80), 0.85))
tgt = (0.004, 0.045, 0.023)
S.area_light("key", (0.16, -0.02, 0.16), tgt, 0.25, 3.0, (1.0, 0.97, 0.92))
S.area_light("fill", (-0.10, 0.12, 0.12), tgt, 0.3, 0.8)
S.area_light("side", (0.20, 0.06, 0.05), tgt, 0.25, 2.4)
S.area_light("rim", (0.05, 0.22, 0.14), tgt, 0.2, 1.2)
S.camera((0.215, 0.004, 0.070), tgt, lens=84)
bpy.context.scene.cycles.max_bounces = 4
bpy.context.scene.view_settings.exposure = -2.6

for f in range(F0, min(F1, len(FR))):
    m = FR[f]
    t = m["t"]
    root.rotation_euler = (math.radians(90 - t), 0, 0)
    set_wires(m["X"], t)
    S.output(os.path.join(OUT, f"f{f:04d}.png"), RW, RH, SAMP)
