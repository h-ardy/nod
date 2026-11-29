"""
Nod desk case v4, parametric CadQuery model.

Shape: a low base with the key facing up, and the screen leaning back 30 degrees behind it.
The XIAO lies flat at the back with straight header pins pointing up, so the screen cable's
Dupont plugs push straight on. USB-C comes out the back. One side of the case is a screw-on lid.

Axes (mm):  X = width, Y = front (0) to back, Z = up from the desk.
Print:      shell with its closed side on the bed, lid flat. No supports.
Run:        python3 nod_desk.py   -> STL + STEP files in ./out

Part sizes used (see README notes in the fit check for which are catalog values):
  Waveshare 1.47in LCD Module   board 22.0 x 38.5, display 17.39 x 32.35, PH2.0 8-pin plug
  Kailh Choc v1 (PG1350)        13.8 plate cut, 15 x 15 top, 3.0 travel
  Seeed XIAO nRF52840           21.0 x 17.8 board, pin rows 15.24 apart, 7 pins a side
  2.54 mm header                2.54 spacer, 6.0 pin above it, 3.0 below
  Dupont female housing         2.54 x 2.6 x 14.0
  LiPo (Adafruit 2750)          36 x 19.6 x 5.2
"""
import os, math
import cadquery as cq

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")

# ---------------------------------------------------------------- envelope
WALL = 2.4                    # every wall, and the lid
W = 26.0 + 2 * WALL           # outside width: 26 inside
XC, XO = -W / 2 + WALL, W / 2 - WALL          # inner faces: closed side, lid side
TILT = 30.0                   # screen leans back this far from upright
BASE_H = 16.5                 # top of the key deck

# ---------------------------------------------------------------- key (Kailh Choc v1) and the user's existing keycap (21 x 24)
CAP_W, CAP_L, CAP_R, CAP_CLR = 21.0, 24.0, 2.0, 0.3
CAP_PROUD, CAP_TOP_T, CAP_SKIRT, CAP_SKIRT_D = 0.3, 1.4, 1.2, 1.5
STEM_ABOVE_PLATE, PLATE_T, SW_CUT, TRAVEL = 5.85, 1.2, 13.9, 3.0   # KiSwitch Choc v1 model
SW_PINS = 2.95
WELL_WALL = 1.2
KEY_Y0 = WALL + WELL_WALL                     # front edge of the cap opening
OPEN_W, OPEN_L = CAP_W + 2 * CAP_CLR, CAP_L + 2 * CAP_CLR
KEY_CY = KEY_Y0 + OPEN_L / 2
PLATE_TOP = BASE_H + CAP_PROUD - CAP_TOP_T - STEM_ABOVE_PLATE     # 9.1
PLATE_BOT = PLATE_TOP - PLATE_T

# ---------------------------------------------------------------- screen (Waveshare 1.47in LCD Module)
MOD_W, MOD_L, MOD_FIT = 22.0, 38.5, 0.3
MOD_T = 3.6                   # glass + board (assumed: 2.0 + 1.6)
MOD_CONN = 5.6                # PH2.0 plug behind the board (retailers list the module as 9 mm overall)
WIN_W, WIN_L = 18.4, 33.4     # window for the 17.39 x 32.35 display
BORDER_BOT, BORDER_TOP = 3.4, 7.8
BEZEL, BEZEL_D = 1.6, 0.6     # recessed frame around the window
PLUG_RELIEF = 1.0             # pocket in each side wall where the plug and its wires pass the board edge
FACE_L = BORDER_BOT + MOD_L + MOD_FIT + BORDER_TOP
S_Y0 = KEY_Y0 + OPEN_L + WELL_WALL + 2.0      # where the screen face starts on the deck
a = math.radians(TILT)
UP = (math.sin(a), math.cos(a))               # along the screen face (Y, Z)
BACK = (math.cos(a), -math.sin(a))            # into the case, square to the face
O = (S_Y0, BASE_H)

def face_pt(s, d):
    return (O[0] + UP[0] * s + BACK[0] * d, O[1] + UP[1] * s + BACK[1] * d)

# ---------------------------------------------------------------- battery, in a tray behind the screen
BAT_W, BAT_L, BAT_T = 20.0, 36.0, 5.6    # Adafruit 2750 is 19.6 x 36 x 5.2; modelled a little bigger
BAT_D0 = WALL + MOD_T + MOD_CONN + 0.3        # 11.5
BAT_S0 = BORDER_BOT + 0.5
TRAY_T = 1.2
TOP_T = BAT_D0 + BAT_T + 0.3 + TRAY_T + 0.3 + WALL    # depth of the case top, square to the face

# ---------------------------------------------------------------- XIAO nRF52840 with header pins up
XIAO_W, XIAO_L, XIAO_PCB = 17.8, 21.0, 1.2
XIAO_STAND = 2.5              # under the board: solder tails (1.8) and the battery wires
PIN_ROW_X, PIN_PITCH, PIN_N, PIN_END = 7.62, 2.54, 7, 2.88
HDR_SPACER, DUPONT_L, DUPONT_W, WIRE_BEND = 2.54, 14.0, 2.6, 4.5
USB_W, USB_T, USB_OUT = 8.94, 3.26, 1.5
USB_HOLE = (12.8, 7.2)        # big enough for the cable's plug body
XIAO_Z0 = WALL + XIAO_STAND
XIAO_Z1 = XIAO_Z0 + XIAO_PCB
PLUG_Z1 = XIAO_Z1 + HDR_SPACER + DUPONT_L
# the first row of plugs has to clear the back of the battery tray
_s = (PLUG_Z1 - O[1] + BACK[0] * 0 + 0.5 * (BAT_D0 + BAT_T + 0.3 + TRAY_T)) / UP[1]
XIAO_Y0 = round(face_pt(_s, BAT_D0 + BAT_T + 0.3 + TRAY_T)[0] + 0.8 + DUPONT_W / 2 - PIN_END + 0.6, 1)
END = round(XIAO_Y0 + XIAO_L + 0.3 + WALL, 1)
BACK_H = 37.6                 # height of the back wall

# ---------------------------------------------------------------- lid screws: M4 machine screws cutting their own thread
PILOT_R, PILOT_L = 1.8, 16.0  # 3.6 mm hole (prints near 3.4), 16 deep: takes screws up to about 18 mm long
LID_HOLE_R = 2.3              # 4.6 mm clearance hole, no counterbore, so it prints clean
BOSS_R = 3.7
BOSS_R_FRONT = 3.3            # the front one is squeezed in ahead of the switch
TOPF = face_pt(FACE_L, 0)
TOPB = face_pt(FACE_L, TOP_T)
_b = WALL + BOSS_R + 0.1
BOSSES = [(WALL + BOSS_R_FRONT - 0.1, WALL + BOSS_R_FRONT - 0.1, BOSS_R_FRONT), (S_Y0 + 3.9, _b, BOSS_R),
          face_pt(FACE_L - _b, TOP_T - _b) + (BOSS_R,), (END - _b, BACK_H - _b - 0.3, BOSS_R)]

EAR_R, EAR_T = float(os.environ.get("NOD_EAR_R", "6.0")), 0.4


def box(x0, x1, y0, y1, z0, z1):
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def tilted(x0, x1, s0, s1, d0, d1):
    """Box in screen coordinates: s up the face from the deck, d into the case."""
    b = cq.Workplane("XY").box(x1 - x0, s1 - s0, d1 - d0, centered=False).translate((x0, s0, -d1))
    return b.rotate((0, 0, 0), (1, 0, 0), 90 - TILT).translate((0, O[0], O[1]))


def xcyl(y, z, r, x0, x1):
    return cq.Workplane("YZ").workplane(offset=x0).center(y, z).circle(r).extrude(x1 - x0)


PROFILE = [(0, 0), (0, BASE_H), O, TOPF, TOPB, (END, BACK_H), (END, 0)]
RADII = [2.5, 5.0, 3.0, 5.0, 6.0, 6.0, 2.5]
SIDE_CHAMFER = 1.4
GROOVE_IN, GROOVE_W, GROOVE_D = 3.2, 1.0, 0.6     # panel line set into both side faces


def _solid(pts, radii, x0, x1):
    s = cq.Workplane("YZ").workplane(offset=x0).polyline(pts).close().extrude(x1 - x0)
    for (y, z), r in zip(pts, radii):
        if r < 0.3:
            continue
        sel = cq.selectors.BoxSelector((x0 - 1, y - 0.3, z - 0.3), (x1 + 1, y + 0.3, z + 0.3), boundingbox=False)
        s = s.edges(sel).fillet(r)
    return s


def outer(x0=-W / 2, x1=W / 2):
    return _solid(PROFILE, RADII, x0, x1)


def inset(d, x0, x1):
    """The profile moved in by d, with matching corner rounds."""
    from shapely.geometry import Polygon
    inner = Polygon(PROFILE).buffer(-d, join_style=2, mitre_limit=10)
    ipts = list(inner.exterior.coords)[:-1]
    assert len(ipts) == len(PROFILE)
    radii = []
    for (y, z) in ipts:
        i = min(range(len(PROFILE)), key=lambda k: (PROFILE[k][0] - y) ** 2 + (PROFILE[k][1] - z) ** 2)
        radii.append(RADII[i] + d if i == 2 else RADII[i] - d)
    return _solid(ipts, radii, x0, x1)


def cavity(x0, x1):
    return inset(WALL, x0, x1)


def groove(x0, x1):
    return inset(GROOVE_IN, x0, x1).cut(inset(GROOVE_IN + GROOVE_W, x0 - 1, x1 + 1))


def ears(x0, x1):
    e = None
    for (y, z) in (PROFILE[0], PROFILE[6], TOPF, (END, BACK_H)):
        d = xcyl(y, z, EAR_R, x0, x1)
        e = d if e is None else e.union(d)
    return e


def make_shell(with_ears=False):
    s = outer(-W / 2, XO)
    s = s.faces("<X").edges().chamfer(SIDE_CHAMFER)
    s = s.cut(groove(-W / 2 - 0.01, -W / 2 + GROOVE_D))
    s = s.cut(cavity(XC, XO + 1))

    # ---- key well: a block under the deck holding the Choc plate
    well = box(XC - 0.01, XO, WALL, KEY_Y0 + OPEN_L + WELL_WALL, PLATE_BOT, BASE_H - WALL + 0.01)
    s = s.union(well)
    s = s.cut(cq.Workplane("XY").workplane(offset=PLATE_TOP).center(0, KEY_CY).rect(OPEN_W, OPEN_L)
              .extrude(BASE_H - PLATE_TOP + 1).edges("|Z").fillet(CAP_R + CAP_CLR))
    s = s.cut(box(-SW_CUT / 2, SW_CUT / 2, KEY_CY - SW_CUT / 2, KEY_CY + SW_CUT / 2, PLATE_BOT - 1, PLATE_TOP + 0.01))

    # ---- screen: window, end ledges, one side rib (the lid carries the other)
    sc = BORDER_BOT + (MOD_L + MOD_FIT) / 2
    win = (cq.Workplane("XY").box(WIN_W, WIN_L, WALL + 2, centered=(True, True, False)).edges("|Z").fillet(1.2)
           .translate((0, sc, -WALL - 1)).rotate((0, 0, 0), (1, 0, 0), 90 - TILT).translate((0, O[0], O[1])))
    s = s.cut(win)
    bez = (cq.Workplane("XY").box(WIN_W + 2 * BEZEL, WIN_L + 2 * BEZEL, BEZEL_D + 1, centered=(True, True, False))
           .edges("|Z").fillet(1.2 + BEZEL)
           .translate((0, sc, -BEZEL_D)).rotate((0, 0, 0), (1, 0, 0), 90 - TILT).translate((0, O[0], O[1])))
    s = s.cut(bez)
    m0, m1 = BORDER_BOT, BORDER_BOT + MOD_L + MOD_FIT
    s = s.union(tilted(XC - 0.01, MOD_W / 2, m0 - 1.3, m0 - 0.1, WALL - 0.01, WALL + 4.0))
    s = s.union(tilted(XC - 0.01, MOD_W / 2, m1 + 0.1, m1 + 1.3, WALL - 0.01, WALL + 4.0))
    for r0, r1 in SIDE_RIBS:
        s = s.union(tilted(XC - 0.01, -MOD_W / 2 - 0.15, r0, r1, WALL - 0.01, WALL + 3.4))

    # ---- relief in the closed side wall beside the screen plug (the lid has the same)
    s = s.cut(tilted(XC - PLUG_RELIEF, XC + 0.01, PLUG_S[0], PLUG_S[1], WALL + 1.0, WALL + MOD_T + MOD_CONN + 4.0))

    # ---- battery tray: a shelf under the battery and a low fence behind it
    f0 = BAT_D0 + BAT_T + 0.3
    s = s.union(tilted(XC - 0.01, BAT_W / 2 + 0.7, BAT_S0 - 0.1 - TRAY_T, BAT_S0 - 0.1, BAT_D0 - 0.1, f0 + TRAY_T))
    s = s.union(tilted(XC - 0.01, BAT_W / 2 + 0.7, BAT_S0 - 0.1 - TRAY_T, BAT_S0 + 11.0, f0, f0 + TRAY_T))

    # ---- XIAO seat: front stop, tape pad (45 degree lead-in so it prints), side guide
    s = s.union(box(XC - 0.01, XIAO_W / 2 + 0.6, XIAO_Y0 - 1.4, XIAO_Y0 - 0.2, WALL - 0.01, XIAO_Z1 + 0.8))
    h = XIAO_STAND
    pad = (cq.Workplane("XZ").workplane(offset=-(XIAO_Y0 + 3.0))
           .polyline([(-5.0 - h, WALL - 0.01), (-5.0, XIAO_Z0), (5.0, XIAO_Z0), (5.0, WALL - 0.01)]).close().extrude(-8.0))
    s = s.union(pad)
    s = s.union(box(XC - 0.01, -XIAO_W / 2 - 0.25, XIAO_Y0, XIAO_Y0 + 8.0, WALL - 0.01, XIAO_Z1 + 1.3))

    # ---- lid screw bosses, full width
    for (y, z, r) in BOSSES:
        s = s.union(xcyl(y, z, r, XC - 0.01, XO))
    for (y, z, r) in BOSSES:
        s = s.cut(xcyl(y, z, PILOT_R, XO - PILOT_L, XO + 1))

    # ---- USB-C opening in the back wall
    uz = XIAO_Z1 + USB_T / 2
    s = s.cut(cq.Workplane("XZ").workplane(offset=-(END + 1)).center(0, uz).rect(*USB_HOLE).extrude(WALL + 2)
              .edges("|Y").fillet(2.2))
    if with_ears:
        s = s.union(ears(-W / 2, -W / 2 + EAR_T))
    return s


_m0, _m1 = BORDER_BOT, BORDER_BOT + MOD_L + MOD_FIT
PLUG_S = (_m0 + 6.0, _m1 - 6.0)               # where the PH plug and its wires can be, either way up
SIDE_RIBS = ((_m0, PLUG_S[0] - 0.5), (PLUG_S[1] + 0.5, _m1))


def make_lid(with_ears=False):
    lid = outer(XO, W / 2)
    lid = lid.faces(">X").edges().chamfer(SIDE_CHAMFER)
    lid = lid.cut(groove(W / 2 - GROOVE_D, W / 2 + 0.01))
    # screen side rib and XIAO side guide, the mirror of the ones in the shell
    for r0, r1 in SIDE_RIBS:
        lid = lid.union(tilted(MOD_W / 2 + 0.15, XO + 0.01, r0, r1, WALL + 0.4, WALL + 3.4))
    lid = lid.union(box(XIAO_W / 2 + 0.25, XO + 0.01, XIAO_Y0, XIAO_Y0 + 8.0, WALL + 0.4, XIAO_Z1 + 1.3))
    lid = lid.cut(tilted(XO - 0.01, XO + PLUG_RELIEF, PLUG_S[0], PLUG_S[1], WALL + 1.0, WALL + MOD_T + MOD_CONN + 4.0))
    for (y, z, r) in BOSSES:
        lid = lid.cut(xcyl(y, z, LID_HOLE_R, XO - 1, W / 2 + 1))
    if with_ears:
        lid = lid.union(ears(W / 2 - EAR_T, W / 2))
    return lid


def make_keycap(pressed=False, legs=True):
    """The existing 21 x 24 Nod keycap, in place on the deck."""
    top = BASE_H + CAP_PROUD
    under = top - CAP_TOP_T
    def rr(w, l, r, z0, z1):
        return (cq.Workplane("XY").workplane(offset=z0).center(0, KEY_CY).rect(w, l).extrude(z1 - z0).edges("|Z").fillet(r))
    cap = rr(CAP_W, CAP_L, CAP_R, under, top).faces(">Z").edges().chamfer(0.5)
    skirt = rr(CAP_W, CAP_L, CAP_R, under - CAP_SKIRT_D, under + 0.01).cut(
        rr(CAP_W - 2 * CAP_SKIRT, CAP_L - 2 * CAP_SKIRT, 0.8, under - 5, under + 1))
    cap = cap.union(skirt)
    if legs:
        for sx in (-1, 1):
            x = sx * 5.7 / 2
            cap = cap.union(box(x - 0.64, x + 0.64, KEY_CY - 1.5, KEY_CY + 1.5, under - 3.0, under + 0.01))
    return cap.translate((0, 0, -TRAVEL)) if pressed else cap


def parts():
    """Every component as a block at its real size, for the fit check and the pictures."""
    p = {}
    m0 = BORDER_BOT + MOD_FIT / 2
    p["screen glass + board"] = tilted(-MOD_W / 2, MOD_W / 2, m0, m0 + MOD_L, WALL, WALL + MOD_T)
    p["screen plug + wires zone"] = tilted(-MOD_W / 2, MOD_W / 2, PLUG_S[0], PLUG_S[1], WALL + MOD_T, WALL + MOD_T + MOD_CONN)
    # the plug body and the first bend of its wires, past the board edge on either side
    for nm, sx in (("L", -1), ("R", 1)):
        xa, xb = sorted((sx * MOD_W / 2, sx * (MOD_W / 2 + 2.8)))
        p[f"plug overhang + wire bend {nm}"] = tilted(xa, xb, PLUG_S[0] + 0.3, PLUG_S[1] - 0.3, WALL + MOD_T, WALL + MOD_T + MOD_CONN)
    p["battery"] = tilted(-BAT_W / 2, BAT_W / 2, BAT_S0, BAT_S0 + BAT_L, BAT_D0, BAT_D0 + BAT_T)
    p["switch top"] = box(-7.5, 7.5, KEY_CY - 7.5, KEY_CY + 7.5, PLATE_TOP, PLATE_TOP + 2.8)
    p["switch body"] = box(-6.9, 6.9, KEY_CY - 6.9, KEY_CY + 6.9, PLATE_TOP - 2.2, PLATE_TOP)
    p["switch pins + solder"] = box(-6.0, 6.0, KEY_CY - 6.0, KEY_CY + 6.0, PLATE_TOP - 2.2 - SW_PINS - 1.5, PLATE_TOP - 2.2)
    y0 = XIAO_Y0
    p["xiao board"] = box(-XIAO_W / 2, XIAO_W / 2, y0, y0 + XIAO_L, XIAO_Z0, XIAO_Z1)
    p["xiao usb-c"] = box(-USB_W / 2, USB_W / 2, y0 + XIAO_L - 6.0, y0 + XIAO_L + USB_OUT, XIAO_Z1, XIAO_Z1 + USB_T)
    p["xiao shield + parts"] = box(-6.2, 6.2, y0 + 0.3, y0 + XIAO_L - 6.2, XIAO_Z1, XIAO_Z1 + 2.6)
    py0 = y0 + PIN_END - PIN_PITCH / 2
    py1 = py0 + PIN_N * PIN_PITCH
    for name, sx in (("L", -1), ("R", 1)):
        x0, x1 = sorted((sx * (PIN_ROW_X - 1.27), sx * (PIN_ROW_X + 1.27)))
        p[f"header spacer {name}"] = box(x0, x1, py0, py1, XIAO_Z1, XIAO_Z1 + HDR_SPACER)
        xa, xb = sorted((sx * (PIN_ROW_X - DUPONT_W / 2), sx * (PIN_ROW_X + DUPONT_W / 2)))
        p[f"dupont plugs {name}"] = box(xa, xb, py0, py1, XIAO_Z1 + HDR_SPACER, PLUG_Z1)
        p[f"wire bend {name}"] = box(xa, xb, py0, py1, PLUG_Z1, PLUG_Z1 + WIRE_BEND)
        p[f"solder tails {name}"] = box(sx * PIN_ROW_X - 0.5, sx * PIN_ROW_X + 0.5, py0, py1, XIAO_Z0 - 1.8, XIAO_Z0)
    uz = XIAO_Z1 + USB_T / 2
    p["usb cable plug"] = (cq.Workplane("XZ").workplane(offset=-(END + 12)).center(0, uz).rect(12.4, 6.8)
                           .extrude(END + 12 - (y0 + XIAO_L + USB_OUT + 0.05)).edges("|Y").fillet(2.4))
    return p


def export_stl(shape, path, tol=0.01):
    cq.exporters.export(shape, path, tolerance=tol, angularTolerance=0.05)
    import trimesh
    m = trimesh.load(path)
    m.merge_vertices(digits_vertex=4)
    m = max(m.split(only_watertight=False), key=lambda q: len(q.faces))
    trimesh.repair.fill_holes(m); trimesh.repair.fix_normals(m)
    m.export(path)
    return m.is_watertight, [round(float(v), 1) for v in m.extents]


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    shell, lid = make_shell(True), make_lid(True)
    # print orientation: shell closed side down, lid outside face down
    sp = shell.rotate((0, 0, 0), (0, 1, 0), -90).translate((0, 0, W / 2))
    lp = lid.rotate((0, 0, 0), (0, 1, 0), 90).translate((0, 0, W / 2))
    print("shell", export_stl(sp, os.path.join(OUT, "nod_desk_shell.stl")))
    print("lid", export_stl(lp, os.path.join(OUT, "nod_desk_lid.stl")))
    asm = (cq.Assembly(name="nod_desk")
           .add(make_shell(), name="shell", color=cq.Color(0.12, 0.12, 0.13))
           .add(make_lid(), name="lid", color=cq.Color(0.2, 0.2, 0.22))
           .add(make_keycap(), name="keycap", color=cq.Color(0.85, 0.47, 0.34)))
    for k, v in parts().items():
        asm.add(v, name=k.replace(" ", "_").replace("+", "and"), color=cq.Color(0.4, 0.6, 0.8))
    asm.save(os.path.join(OUT, "nod_desk_assembly.step"))
    print("size", W, END, round(max(TOPF[1], TOPB[1]), 1), "XIAO_Y0", XIAO_Y0)
