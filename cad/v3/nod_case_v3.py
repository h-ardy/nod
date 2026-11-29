"""
Nod module case v3 (draft), parametric CadQuery model.

v3 is built around plug-and-play wiring: straight male header pins soldered under the XIAO, and the
screen's Dupont wires pushed onto them. A plugged pin stands about 17 mm off the board, so the XIAO
gets its own bay at the bottom end, lying flat behind the front wall, and the case is deeper.
Everything else is v2 (wire pockets, chamfered bed edges, open switch hole, magnets, no side connectors).

Assumed sizes (not measured, check before printing):
  - 2.54 mm male header: 2.5 mm plastic spacer, about 6 mm of pin below it.
  - Dupont female housing: 2.54 x 2.54 x 14 mm, slid fully onto the pin and seated on the spacer.
  - 3 mm for the wires to bend 90 degrees out of the housing ends.

Axes (mm):  X = width (left/right), Y = height (0 = bottom end, USB-C side),
            Z = depth (0 = front face, negative toward the back).
Run:   python3 nod_case_v3.py      -> writes STL + STEP files into ./out
"""
import os
import cadquery as cq

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")

# ---------------------------------------------------------------- envelope
# ---------------------------------------------------------------- XIAO bay (v3), worked out first because it sets the depth
XIAO_W, XIAO_L, XIAO_PCB = 17.8, 21.0, 1.2
XIAO_Y0 = 3.1                        # USB-C end, so the plug reaches through the bottom wall
USB_W, USB_T = 8.94, 3.26
USB_FRONT_Z = -3.2                   # front of the USB-C shell; keeps 1.2 mm of front wall over the cable recess
usb_cz = USB_FRONT_Z - USB_T / 2
XIAO_TOP_Z = USB_FRONT_Z - USB_T     # component side faces the front wall
XIAO_BOT_Z = XIAO_TOP_Z - XIAO_PCB   # pins come out of this face, toward the lid
HDR_SPACER, DUPONT_L, WIRE_BEND = 2.5, 14.0, 3.0
PIN_ROW_X = 7.62                     # XIAO pin rows sit 15.24 mm apart
PIN_PITCH, PIN_N = 2.54, 7
plug_end_z = XIAO_BOT_Z - HDR_SPACER - DUPONT_L          # back end of the Dupont housings
BAY_Y1 = XIAO_Y0 + XIAO_L + 1.0                          # top of the bay

# ---------------------------------------------------------------- envelope
LID_T = 1.6
D = round(-(plug_end_z - WIRE_BEND) + LID_T + 0.5, 1)    # depth follows the plugs (about 29 mm)
W = 26.4
EDGE_R = 1.5                         # round on the four long corner edges
BED_CHAMFER = 0.8                    # 45 degree chamfer on the front and back face edges (they print on the bed)
WALL_SIDE = 1.9                      # left/right walls (v2: was 1.4, so the inside is unchanged)
WALL_END = 2.0                       # top/bottom walls
FRONT = 2.0                          # front wall
SHELL_D = D - LID_T
IN_X = W / 2 - WALL_SIDE             # 11.3 (inner half width)

# ---------------------------------------------------------------- screen (Waveshare 1.47in LCD Module, 22.0 x 38.5 mm)
MOD_W, MOD_L, FIT = 22.0, 38.5, 0.3
WIN_W, WIN_H = 18.4, 33.4            # visible area of the 1.47in panel
WIN_DY = 0.0                         # shift the window if your module's glass is off-centre
BEZEL = 0.5                          # stepped bevel around the window

# ---------------------------------------------------------------- key (Kailh Choc v1, PG1350)
KEY_CY = None                        # set below, right above the XIAO bay
CAP_W, CAP_H, CAP_R = 21.0, 24.0, 2.0
CAP_CLR = 0.3
OPEN_W, OPEN_H = CAP_W + 2 * CAP_CLR, CAP_H + 2 * CAP_CLR
WELL_WALL = 1.2
PLATE_T = 1.2                        # Choc plate thickness
SW_CUT = 13.8 + 0.1                  # Choc plate cut-out + print allowance
SACRIFICIAL_T = float(os.environ.get("NOD_SAC", "0"))                    # v2: off, the switch hole is open. Set NOD_SAC=0.2 for a cut-out bridge layer
STEM_TOP_ABOVE_PLATE = 5.8           # PG1350 drawing
CAP_PROUD = 0.3                      # cap top sits this far above the front face at rest
CAP_TOP_T = 1.4
CAP_SKIRT, CAP_SKIRT_DEPTH = 1.2, 1.5
LEG_D, LEG_PITCH, LEG_LEN = 3.0, 5.7, 3.0
FDM_LEGS = (1.20, 1.28, 1.35)        # the drawing's leg sizes, which fit the switch when printed in PLA
TRAVEL = 3.0
cap_under_z = CAP_PROUD - CAP_TOP_T                     # -1.1
PLATE_TOP_Z = cap_under_z - STEM_TOP_ABOVE_PLATE        # -6.9
PLATE_BOT_Z = PLATE_TOP_Z - PLATE_T                     # -8.1
KEY_CY = BAY_Y1 + OPEN_H / 2 + WELL_WALL
WELL_Y0 = KEY_CY - OPEN_H / 2 - WELL_WALL
WELL_Y1 = KEY_CY + OPEN_H / 2 + WELL_WALL
MOD_GAP = 3.7                        # v2 gap between the key well and the screen's stop tabs
MOD_Y0 = WELL_Y1 + MOD_GAP + 1.0     # stop tabs sit here (1 mm thick)
MOD_Y1 = MOD_Y0 + MOD_L + FIT
H = round(MOD_Y1 + WALL_END, 1)
Y_IN0, Y_IN1 = WALL_END, H - WALL_END
MOD_CY = (MOD_Y0 + MOD_Y1) / 2

# ---------------------------------------------------------------- battery (Adafruit 2750, 36 x 19.6 x 5.2)
BAT = (19.6, 36.0, 5.2)
BAT_Y0 = MOD_Y0 + 0.8
BAT_Z_FRONT = -10.4

# ---------------------------------------------------------------- XIAO holders in the bay (v3)
RAIL_T = IN_X - XIAO_W / 2 - 0.2      # side rails fill the gap between the board edge and the wall
USB_OPEN = (9.6, 4.4)
USB_RECESS = (12.8, 7.2, 1.2)            # pocket for the cable plug, so the plug reaches the board

# ---------------------------------------------------------------- screen cable relief (v2)
# The module's 8-pin plug sits on its back near one long edge and the wires leave it sideways,
# straight into the side wall. Measured from the build photo: the plug spans about y = 43 to 61.
WIRE_Y0, WIRE_Y1 = MOD_Y1 - 34.2, MOD_Y1 - 10.2   # same spot on the screen as v2
WIRE_Z0 = -12.0                      # pocket runs from the front wall back to here (battery front is -10.4)
WIRE_DEPTH = 1.1                     # cut into the side wall; leaves 0.8 mm (two 0.4 mm lines)

# ---------------------------------------------------------------- magnets (K&J D41-N52); side connectors removed in v2
MAG_D, MAG_T = 6.35 + 0.2, 1.59 + 0.16
MAG_YS = (round(KEY_CY, 1), round(H - 10.0, 1))
MAG_Z = -SHELL_D + 4.0
MAG_BOSS_R, MAG_BOSS_IN = 3.9, 1.0

# ---------------------------------------------------------------- lid fixing: one M2 screw at the top, two hooks at the bottom
SCREW_Y, BOSS_R, PILOT_R = H - 3.5, 2.5, 0.85
BOSS_FRONT_Z = -18.0
HOOK_X = (6.8, 10.2)
HOOK_Z = (-SHELL_D + 1.2, -SHELL_D + 2.0)


def box(x0, x1, y0, y1, z0, z1):
    return (cq.Workplane("XY")
            .box(x1 - x0, y1 - y0, z1 - z0, centered=False)
            .translate((x0, y0, z0)))


def rrect_z(w, h, r, cx, cy, z0, z1):
    """Rounded rectangle prism along Z."""
    return (cq.Workplane("XY").workplane(offset=z0).center(cx, cy)
            .rect(w, h).extrude(z1 - z0).edges("|Z").fillet(r))


def mirror_x(solid):
    return solid.union(solid.mirror("YZ"))


def body():
    b = box(-W / 2, W / 2, 0, H, -D, 0)
    # Rounds only on the four corner edges, which stand upright on the printer. The edges around
    # the front and back faces lie on the bed, where a round starts as a thin overhang and prints
    # ragged, so they get a 45 degree chamfer instead.
    b = b.edges("|Z").fillet(EDGE_R)
    return b.faces(">Z or <Z").edges().chamfer(BED_CHAMFER)


def wire_pocket():
    """Pocket in the +X side wall for the screen cable (mirror it for the other side)."""
    x0, x1 = IN_X - 0.01, IN_X + WIRE_DEPTH
    pts = [(x0, -FRONT), (x1, -FRONT), (x1, WIRE_Z0 + WIRE_DEPTH), (x0, WIRE_Z0 - 0.01)]
    # XZ workplane: local (x, y) = world (X, Z), normal -Y; offset -y0 puts it at Y = y0, extrude(-L) runs toward +Y
    return (cq.Workplane("XZ").workplane(offset=-WIRE_Y0)
            .polyline(pts).close().extrude(-(WIRE_Y1 - WIRE_Y0)))


def make_shell():
    outer = body().intersect(box(-W, W, -1, H + 1, -SHELL_D, 1))
    s = outer.cut(box(-IN_X, IN_X, Y_IN0, Y_IN1, -SHELL_D - 1, -FRONT))

    # key well + integral Choc plate
    well = box(-IN_X, IN_X, WELL_Y0, WELL_Y1, PLATE_BOT_Z, -FRONT)
    s = s.union(well)
    # screen stop tabs at the bottom end of the module (middle left open for its cable)
    tab = box(IN_X - 3.0, IN_X, MOD_Y0 - 1.0, MOD_Y0, -5.0, -FRONT)
    s = s.union(mirror_x(tab))
    # v3 XIAO bay: side rails hold the board edges, two posts stop it at the top end
    rail = box(XIAO_W / 2 + 0.2, IN_X + 0.01, XIAO_Y0 + 6, XIAO_Y0 + XIAO_L, XIAO_BOT_Z - 2.0, XIAO_TOP_Z + 0.01)
    lip = box(XIAO_W / 2 - 0.8, IN_X + 0.01, XIAO_Y0 + 6, XIAO_Y0 + XIAO_L, XIAO_TOP_Z, -FRONT)
    # the lip is a ledge the board's front face rests on along its edges (castellated pads only, no parts)
    s = s.union(mirror_x(rail)).union(mirror_x(lip))
    # magnet bosses
    for y in MAG_YS:
        boss = (cq.Workplane("YZ").workplane(offset=IN_X - MAG_BOSS_IN)
                .center(y, MAG_Z).circle(MAG_BOSS_R).extrude(MAG_BOSS_IN + 0.01))
        s = s.union(mirror_x(boss))
    # lid screw boss, merged into the top wall
    boss = (cq.Workplane("XY").workplane(offset=-SHELL_D).center(0, SCREW_Y)
            .circle(BOSS_R).extrude(SHELL_D + BOSS_FRONT_Z))
    s = s.union(boss)
    # (no gusset: the battery end sits right under this boss; its 4 mm overhang prints fine as a short bridge)

    # ---- cuts
    s = s.cut(rrect_z(OPEN_W, OPEN_H, CAP_R + CAP_CLR, 0, KEY_CY, PLATE_TOP_Z, 1))
    s = s.cut(box(-SW_CUT / 2, SW_CUT / 2, KEY_CY - SW_CUT / 2, KEY_CY + SW_CUT / 2,
                  PLATE_BOT_Z - 1, PLATE_TOP_Z + 0.01))
    if SACRIFICIAL_T > 0:
        # One thin layer across the switch hole, on the plate's front side. Printed face down, the plate
        # ring would otherwise start in mid air and sag into strings. This layer prints as one bridge
        # between the well walls, the ring stacks on top of it, and you cut it out with a hobby knife.
        s = s.union(box(-SW_CUT / 2 - 0.01, SW_CUT / 2 + 0.01, KEY_CY - SW_CUT / 2 - 0.01, KEY_CY + SW_CUT / 2 + 0.01,
                        PLATE_TOP_Z - SACRIFICIAL_T, PLATE_TOP_Z))
    wy = MOD_CY + WIN_DY
    s = s.cut(rrect_z(WIN_W, WIN_H, 1.0, 0, wy, -FRONT - 1, 1))
    s = s.cut(rrect_z(WIN_W + 2 * BEZEL, WIN_H + 2 * BEZEL, 1.4, 0, wy, -BEZEL, 1))
    for y in MAG_YS:
        pocket = (cq.Workplane("YZ").workplane(offset=W / 2 - MAG_T)
                  .center(y, MAG_Z).circle(MAG_D / 2).extrude(MAG_T + 1))
        s = s.cut(mirror_x(pocket))
    # v2: wire relief beside the screen plug. The back end is a 45 degree slope instead of a flat
    # ceiling, so it prints without a bridge when the shell is printed face down.
    s = s.cut(mirror_x(wire_pocket()))
    # XZ workplane normal is -Y: start 1 mm outside the bottom wall (y = -1) and cut through it toward +Y
    usb = (cq.Workplane("XZ").workplane(offset=1)
           .center(0, usb_cz).rect(*USB_OPEN).extrude(-(WALL_END + 2))
           .edges("|Y").fillet(1.6))
    s = s.cut(usb)
    rec = (cq.Workplane("XZ").workplane(offset=1)
           .center(0, usb_cz).rect(USB_RECESS[0], USB_RECESS[1]).extrude(-(1 + USB_RECESS[2]))
           .edges("|Y").fillet(2.5))
    s = s.cut(rec)
    groove = box(HOOK_X[0] - 0.2, HOOK_X[1] + 0.2, Y_IN0 - 0.9, Y_IN0 + 0.1,
                 HOOK_Z[0] - 0.1, HOOK_Z[1] + 0.1)
    s = s.cut(mirror_x(groove))
    s = s.cut(cq.Workplane("XY").workplane(offset=-SHELL_D - 1).center(0, SCREW_Y)
              .circle(PILOT_R).extrude(8.5))
    return s


def make_lid():
    lid = body().intersect(box(-W, W, -1, H + 1, -D - 1, -SHELL_D))
    top = -SHELL_D
    # v2: no XIAO standoffs or side rails on the lid
    # bottom hooks (vertical leg + nose that enters the groove in the bottom wall)
    leg = box(HOOK_X[0], HOOK_X[1], Y_IN0 + 0.1, Y_IN0 + 0.9, top - 0.01, HOOK_Z[1])
    nose = box(HOOK_X[0], HOOK_X[1], Y_IN0 - 0.7, Y_IN0 + 0.1, HOOK_Z[0], HOOK_Z[1])
    lid = lid.union(mirror_x(leg)).union(mirror_x(nose))
    # screw clearance + counterbore
    lid = lid.cut(cq.Workplane("XY").workplane(offset=-D - 1).center(0, SCREW_Y).circle(1.15).extrude(4))
    lid = lid.cut(cq.Workplane("XY").workplane(offset=-D - 1).center(0, SCREW_Y).circle(2.1).extrude(2.0))
    return lid


def make_keycap(leg_t=1.28, pressed=False, leg_d=None, tip=0.0, dish=True):
    """Keycap in its installed position (at rest, or pressed by TRAVEL)."""
    top = CAP_PROUD
    under = top - CAP_TOP_T
    cap = rrect_z(CAP_W, CAP_H, CAP_R, 0, KEY_CY, under, top)
    cap = cap.faces(">Z").edges().chamfer(0.5)
    skirt = rrect_z(CAP_W, CAP_H, CAP_R, 0, KEY_CY, under - CAP_SKIRT_DEPTH, under + 0.01)
    skirt = skirt.cut(rrect_z(CAP_W - 2 * CAP_SKIRT, CAP_H - 2 * CAP_SKIRT,
                              max(CAP_R - CAP_SKIRT, 0.3), 0, KEY_CY, under - 5, under + 1))
    cap = cap.union(skirt)
    # shallow finger dish, 0.35 mm deep
    dish_r = 60.0
    dish_cut = (cq.Workplane("YZ").workplane(offset=-W).center(KEY_CY, top + dish_r - 0.35)
            .circle(dish_r).extrude(2 * W))
    if dish:
        # Face down on a filament printer the dish would leave the middle of the face in mid air, so
        # the FDM caps skip it and stay flat on the bed.
        cap = cap.cut(dish_cut)
    for sx in (-1, 1):
        x = sx * LEG_PITCH / 2
        ld = leg_d or LEG_D
        leg = box(x - leg_t / 2, x + leg_t / 2, KEY_CY - ld / 2, KEY_CY + ld / 2, under - LEG_LEN, under + 0.01)
        if tip > 0:
            leg = leg.faces("<Z").edges("|Y").chamfer(min(tip, leg_t / 2 - 0.05))
        cap = cap.union(leg)
    if pressed:
        cap = cap.translate((0, 0, -TRAVEL))
    return cap


EAR_R = float(os.environ.get("NOD_EAR_R", "6.0"))   # anti-warp "mouse ears" at the bed corners; 0 turns them off
EAR_T = 0.4                                          # two 0.2 mm layers: holds the corner down, snaps off after


def with_ears(part):
    """Add thin discs under the four bed-face corners of a part already in print orientation (bed at z = 0)."""
    if EAR_R <= 0:
        return part
    bb = part.val().BoundingBox()
    for x in (bb.xmin, bb.xmax):
        for y in (bb.ymin, bb.ymax):
            part = part.union(cq.Workplane("XY").center(x, y).circle(EAR_R).extrude(EAR_T))
    return part


def export_stl(shape, path, tol=0.01):
    """Export, then drop the sliver triangles OCC leaves at fillet corners so the mesh is watertight."""
    cq.exporters.export(shape, path, tolerance=tol, angularTolerance=0.05)
    try:
        import trimesh
        m = trimesh.load(path)
        m.merge_vertices(digits_vertex=4)
        parts = m.split(only_watertight=False)
        m = max(parts, key=lambda p: len(p.faces))
        trimesh.repair.fill_holes(m)
        trimesh.repair.fix_normals(m)
        m.export(path)
        return m.is_watertight
    except ImportError:
        return None


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    shell, lid = make_shell(), make_lid()
    # print orientation: front face (screen side) flat on the bed, open back facing up
    shell_print = shell.rotate((0, 0, 0), (0, 1, 0), 180)
    print("shell watertight:", export_stl(with_ears(shell_print), os.path.join(OUT, "nod_shell.stl")))
    print("lid watertight:", export_stl(with_ears(lid.translate((0, 0, D))), os.path.join(OUT, "nod_lid.stl")))
    # Filament (FDM): flat top, so the whole face sits on the bed when printed face down.
    # Printed in PLA, all three of these leg sizes fit the switch.
    for t in FDM_LEGS:
        cap = make_keycap(t, dish=False)
        flat = cap.translate((0, -KEY_CY, -CAP_PROUD)).rotate((0, 0, 0), (1, 0, 0), 180)
        print(f"keycap fdm {t} watertight:", export_stl(flat, os.path.join(OUT, f"nod_keycap_fdm_leg{t:.2f}.stl"), 0.01))
    # Resin prints true to size: the drawing's own leg sizes
    for t in (1.20, 1.28):
        cap = make_keycap(t)
        flat = cap.translate((0, -KEY_CY, -CAP_PROUD)).rotate((0, 0, 0), (1, 0, 0), 180)
        print(f"keycap resin {t} watertight:", export_stl(flat, os.path.join(OUT, f"nod_keycap_resin_leg{t:.2f}.stl"), 0.01))
    asm = (cq.Assembly(name="nod_module")
           .add(shell, name="shell", color=cq.Color(0.12, 0.12, 0.13))
           .add(lid, name="lid", color=cq.Color(0.2, 0.2, 0.22))
           .add(make_keycap(), name="keycap", color=cq.Color(0.85, 0.47, 0.34)))
    asm.save(os.path.join(OUT, "nod_module_assembly.step"))
    cq.exporters.export(shell, os.path.join(OUT, "nod_shell.step"))
    cq.exporters.export(lid, os.path.join(OUT, "nod_lid.step"))
    cq.exporters.export(make_keycap(), os.path.join(OUT, "nod_keycap.step"))
    print("done", OUT)
