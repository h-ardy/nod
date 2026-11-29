"""
Nod desk case v5a, parametric CadQuery model: the screen sits in its own pod on a hinge.

The pod pivots on two printed pins held by the base's two side walls (one of them is the
screw-on lid, as in v4). A small steel compression spring pushes a printed shoe up against
the pod's rounded back corner (the barrel). The spring sets the force, so there is no tension
screw: friction holds the pod anywhere from TILT_MIN to TILT_MAX, with light clicks at
DETENTS. The pod rests on the base's back slope at TILT_MAX.

Everything else lives in the base: key in front, battery flat on the floor behind the switch,
XIAO flat at the back with header pins up (Dupont plugs push on), USB-C out the back.
The screen cable leaves the pod through a slot in the barrel, right next to the hinge axis.

Axes (mm):  X = width, Y = front (0) to back, Z = up from the desk.
Pod local:  s = up the screen face from the pod's bottom edge, d = into the pod from the glass.
Run:        python3 nod_v5.py  -> STL + STEP in ./out
"""
import os, math
import cadquery as cq

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
E = os.environ.get

# ---------------------------------------------------------------- tilt
TILT_MIN, TILT_MAX = 15.0, 50.0       # degrees the screen leans back from upright
TILT_SHOW = float(E("NOD_TILT", "30"))
DETENTS = (22.0, 30.0, 40.0)          # light click positions

# ---------------------------------------------------------------- walls
WALL = 2.4                            # top, floor, front and back walls of the base
SIDE_T = 3.0                          # base side walls and the lid (they carry the pivots)
POD_WALL, POD_FRONT, POD_BACK = 1.8, 2.4, 1.6
SIDE_GAP = 0.2                        # each side, pod to side wall

# ---------------------------------------------------------------- screen (Waveshare 1.47in LCD Module), same as v4
MOD_W, MOD_L, MOD_FIT = 22.0, 38.5, 0.3
MOD_T, MOD_CONN = 3.6, 5.6
WIN_W, WIN_L = 18.4, 33.4
BORDER_BOT, BORDER_TOP = 3.4, 7.8
BEZEL, BEZEL_D = 1.6, 0.6
PLUG_RELIEF = 1.0
POD_IN_W = 26.0                       # inside width, as in v4, so the plug and its wires clear the board edge
POD_W = POD_IN_W + 2 * POD_WALL       # 29.6
FACE_L = BORDER_BOT + MOD_L + MOD_FIT + BORDER_TOP     # 50.0
POD_T = POD_FRONT + MOD_T + MOD_CONN + 0.3 + POD_BACK  # 13.5
A = 6.5                               # hinge axis sits this far in from the pod's back and bottom faces
_m0, _m1 = BORDER_BOT, BORDER_BOT + MOD_L + MOD_FIT
PLUG_S = (_m0 + 6.0, _m1 - 6.0)
SIDE_RIBS = ((_m0, PLUG_S[0] - 0.5), (PLUG_S[1] + 0.5, _m1))
SC = BORDER_BOT + (MOD_L + MOD_FIT) / 2

# ---------------------------------------------------------------- base
BASE_W = POD_W + 2 * SIDE_GAP + 2 * SIDE_T            # 36.0
XI = BASE_W / 2 - SIDE_T                              # inner side faces at +-XI (lid on +X)
BASE_H = 17.0                                         # key deck (v4: 16.5; +0.5 so the battery slides under the switch's well)

# key (Kailh Choc v1) and the existing 21 x 24 keycap, same numbers as v4
CAP_W, CAP_L, CAP_R, CAP_CLR = 21.0, 24.0, 2.0, 0.3
CAP_PROUD, CAP_TOP_T, CAP_SKIRT, CAP_SKIRT_D = 0.3, 1.4, 1.2, 1.5
STEM_ABOVE_PLATE, PLATE_T, SW_CUT, TRAVEL = 5.85, 1.2, 13.9, 3.0
SW_PINS = 2.95
WELL_WALL = 1.2
KEY_Y0 = WALL + WELL_WALL
OPEN_W, OPEN_L = CAP_W + 2 * CAP_CLR, CAP_L + 2 * CAP_CLR
KEY_CY = KEY_Y0 + OPEN_L / 2
PLATE_TOP = BASE_H + CAP_PROUD - CAP_TOP_T - STEM_ABOVE_PLATE
PLATE_BOT = PLATE_TOP - PLATE_T
WELL_END = KEY_Y0 + OPEN_L + WELL_WALL

# battery (Adafruit 2750, 36 x 19.6 x 5.2, modelled 36 x 20 x 5.6) flat on the floor behind the switch
BAT_W, BAT_L, BAT_T = 20.0, 36.0, 5.6
BAT_Y0 = KEY_CY + 6.9 + 0.3

# XIAO nRF52840, header pins up, as in v4
XIAO_W, XIAO_L, XIAO_PCB = 17.8, 21.0, 1.2
XIAO_STAND = 2.5
PIN_ROW_X, PIN_PITCH, PIN_N, PIN_END = 7.62, 2.54, 7, 2.88
HDR_SPACER, DUPONT_L, DUPONT_W, WIRE_BEND = 2.54, 14.0, 2.6, 4.5
USB_W, USB_T, USB_OUT = 8.94, 3.26, 1.5
USB_HOLE = (12.8, 7.2)
XIAO_Z0 = WALL + XIAO_STAND
XIAO_Z1 = XIAO_Z0 + XIAO_PCB
PLUG_Z1 = XIAO_Z1 + HDR_SPACER + DUPONT_L
TOP_H = round(PLUG_Z1 + WIRE_BEND + 0.6 + WALL, 1)    # height of the back block

# ---------------------------------------------------------------- hinge
PIN_R, PIN_L = 3.0, SIDE_T - 0.4      # printed pins on the pod, in blind holes in the side walls
HOLE_R = PIN_R + 0.2
CRADLE_CLR, CRADLE_T = 0.5, 2.0       # gap under the barrel, and the cradle's own thickness
EAR_R = 10.0                          # side walls grow a round ear around the axis
SHOE_X0, SHOE_X1 = -XI + 0.6, -BAT_W / 2 - 0.9    # brake shoe on the closed side, beside the battery
SHOE_LEN, SHOE_H, SHOE_CLR = 4.0, 4.0, 0.2
SPRING_SET = 7.0                      # installed spring length (spring free length should be about 10)
NOTCH_D = 0.35                        # detent groove depth in the barrel
WIRE_X = (4.5, 12.0)                  # where the screen cable crosses from pod to base (lid side)

# axis placement: the pod's front-bottom edge clears the deck by 0.5 at TILT_MIN,
# and sits behind the key well
def _up(t):
    a = math.radians(t)
    return (math.sin(a), math.cos(a))

def _back(t):
    a = math.radians(t)
    return (math.cos(a), -math.sin(a))

def _rel(s, d, t):
    """Pod-local point (s, d) relative to the axis, in world (dY, dZ), at lean t."""
    u, v = s - A, d - (POD_T - A)
    U, B = _up(t), _back(t)
    return (u * U[0] + v * B[0], u * U[1] + v * B[1])

_TS = [TILT_MIN + i * (TILT_MAX - TILT_MIN) / 70 for i in range(71)]
_lo = min(_rel(0, 0, t)[1] for t in _TS)
Z_AX = round(BASE_H - _lo + 0.6, 2)
Y_AX = round(WELL_END + 0.6 - min(_rel(0, 0, t)[0] for t in _TS), 2)

# back slope: the pod's back face at TILT_MAX lies on it
_P0 = (Y_AX + A * _back(TILT_MAX)[0], Z_AX + A * _back(TILT_MAX)[1])
SLOPE = _up(TILT_MAX)[1] / _up(TILT_MAX)[0]            # dZ/dY
def slope_z(y):
    return _P0[1] + (y - _P0[0]) * SLOPE
Y_SLOPE0 = _P0[0] + (BASE_H - _P0[1]) / SLOPE          # where the slope leaves the deck
Y_SLOPE1 = _P0[0] + (TOP_H - _P0[1]) / SLOPE           # where it meets the flat back top
# XIAO as far forward as the slope allows: front plug row plus its wire bend under the slope's inside
_inner_drop = WALL / math.cos(math.atan(SLOPE))
_need = PLUG_Z1 + WIRE_BEND + 0.5
_y_row = _P0[0] + (_need + _inner_drop - _P0[1]) / SLOPE
XIAO_Y0 = round(max(_y_row - PIN_END + PIN_PITCH / 2 + DUPONT_W / 2, BAT_Y0 + BAT_L + 1.7), 1)   # the XIAO's front stop is the battery's back stop
END = round(XIAO_Y0 + XIAO_L + 0.3 + WALL, 1)

FOOT_R, FOOT_D = 4.2, 0.8       # rubber foot pockets

# lid screws (M4 cutting their own thread, as in v4)
PILOT_R, LID_HOLE_R = 1.8, 2.3


def box(x0, x1, y0, y1, z0, z1):
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def xcyl(y, z, r, x0, x1):
    return cq.Workplane("YZ").workplane(offset=x0).center(y, z).circle(r).extrude(x1 - x0)


def yz_poly(pts, x0, x1):
    return cq.Workplane("YZ").workplane(offset=x0).polyline(pts).close().extrude(x1 - x0)


def sector(cy, cz, r0, r1, a0, a1, x0, x1, n=24):
    """Annular sector around an X axis through (cy, cz); angles in degrees, 0 = straight down, + toward +Y."""
    pts = []
    for i in range(n + 1):
        a = math.radians(a0 + (a1 - a0) * i / n)
        pts.append((cy + r1 * math.sin(a), cz - r1 * math.cos(a)))
    for i in range(n, -1, -1):
        a = math.radians(a0 + (a1 - a0) * i / n)
        pts.append((cy + r0 * math.sin(a), cz - r0 * math.cos(a)))
    return yz_poly(pts, x0, x1)


# ================================================================ pod
def to_world(shape, t):
    """Move a shape built in pod-local (x, y = s, z = -d) to its place at lean t."""
    return (shape.translate((0, -A, POD_T - A))
            .rotate((0, 0, 0), (1, 0, 0), 90 - t)
            .translate((0, Y_AX, Z_AX)))


def pod_box(x0, x1, s0, s1, d0, d1):
    return box(x0, x1, s0, s1, -d1, -d0)


def _pod_profile(inset=0.0):
    """Side profile (s, -d) with the rounded back-bottom corner centred on the axis."""
    r = A - inset
    ca, cb = A, -(POD_T - A)
    pts = [(inset, -inset), (FACE_L - inset, -inset), (FACE_L - inset, -(POD_T - inset)), (A, -(POD_T - inset))]
    n = 16
    for i in range(1, n):
        a = math.radians(90 * i / n)
        pts.append((ca - r * math.sin(a), cb - r * math.cos(a)))
    pts.append((inset, cb))
    return pts


def make_pod():
    hw = POD_W / 2
    p = cq.Workplane("YZ").workplane(offset=-hw).polyline(_pod_profile()).close().extrude(POD_W)
    try:
        p = p.edges("|X and >Y").fillet(3.0)
        p = p.edges("|X and >Z").edges("<Y").fillet(1.5)
    except Exception:
        pass
    # inside, open at the back for the cover
    cav = _pod_profile(0)
    inner = [(1.6, -POD_FRONT), (FACE_L - 1.6, -POD_FRONT), (FACE_L - 1.6, -(POD_T - POD_BACK)),
             (A, -(POD_T - POD_BACK))]
    r = A - 1.6
    n = 16
    for i in range(1, n):
        a = math.radians(90 * i / n)
        inner.append((A - r * math.sin(a), -(POD_T - A) - r * math.cos(a)))
    inner.append((1.6, -(POD_T - A)))
    p = p.cut(cq.Workplane("YZ").workplane(offset=-POD_IN_W / 2).polyline(inner).close().extrude(POD_IN_W))
    # back opening, with a 0.8 ledge round it for the 1.0 cover; snap grooves in the ledge walls
    p = p.cut(pod_box(-POD_IN_W / 2, POD_IN_W / 2, A + 0.4, FACE_L - 1.6, POD_T - POD_BACK - 0.01, POD_T + 1))
    p = p.cut(pod_box(-POD_IN_W / 2 - 0.8, POD_IN_W / 2 + 0.8, A - 0.4, FACE_L - 0.8, POD_T - COVER_T, POD_T + 1))
    for sx in (-1, 1):
        for s in (SNAP_S, A + 6.0):
            xa, xb = sorted((sx * (POD_IN_W / 2 + 0.8 - 0.01), sx * (POD_IN_W / 2 + 0.8 + 0.35)))
            p = p.cut(pod_box(xa, xb, s - 2.3, s + 2.3, POD_T - COVER_T + 0.15, POD_T - 0.15))
    # window and recessed bezel
    win = (cq.Workplane("XY").box(WIN_W, WIN_L, POD_FRONT + 2, centered=(True, True, False)).edges("|Z").fillet(1.2)
           .translate((0, SC, -POD_FRONT - 1)))
    p = p.cut(win)
    bez = (cq.Workplane("XY").box(WIN_W + 2 * BEZEL, WIN_L + 2 * BEZEL, BEZEL_D + 1, centered=(True, True, False))
           .edges("|Z").fillet(1.2 + BEZEL).translate((0, SC, -BEZEL_D)))
    p = p.cut(bez)
    # end ledges and side ribs that locate the screen board
    p = p.union(pod_box(-MOD_W / 2, MOD_W / 2, _m0 - 1.3, _m0 - 0.1, POD_FRONT - 0.01, POD_FRONT + 4.0))
    p = p.union(pod_box(-MOD_W / 2, MOD_W / 2, _m1 + 0.1, _m1 + 1.3, POD_FRONT - 0.01, POD_FRONT + 4.0))
    for r0, r1 in SIDE_RIBS:
        for sx in (-1, 1):
            xa, xb = sorted((sx * (POD_IN_W / 2 + 0.01), sx * (MOD_W / 2 + 0.15)))
            p = p.union(pod_box(xa, xb, r0, r1, POD_FRONT - 0.01, POD_FRONT + 3.4))
    # plug relief in both side walls
    for sx in (-1, 1):
        xa, xb = sorted((sx * POD_IN_W / 2, sx * (POD_IN_W / 2 + PLUG_RELIEF)))
        p = p.cut(pod_box(xa, xb, PLUG_S[0], PLUG_S[1], POD_FRONT + 1.0, POD_T - POD_BACK - 0.2))
    # pivot pins
    for sx in (-1, 1):
        x0, x1 = sorted((sx * hw - sx * 0.01, sx * (hw + SIDE_GAP + PIN_L)))
        p = p.union(xcyl(A, -(POD_T - A), PIN_R, x0, x1))
    # cable slot through the barrel, next to the axis
    p = p.cut(_barrel_sector(A - 2.2, A + 1.0, -10, 75, WIRE_X[0], WIRE_X[1]))
    # detent grooves where the shoe rides (closed side)
    for t in DETENTS:
        g = _barrel_groove(t)
        p = p.cut(g)
    return p


def _barrel_sector(r0, r1, a0, a1, x0, x1):
    """Sector of the barrel in pod-local coords; angle 0 = pod 'down' (-s), + toward the back (+d)."""
    ca, cb = A, -(POD_T - A)
    pts = []
    n = 20
    for i in range(n + 1):
        a = math.radians(a0 + (a1 - a0) * i / n)
        pts.append((ca - r1 * math.cos(a), cb - r1 * math.sin(a)))
    for i in range(n, -1, -1):
        a = math.radians(a0 + (a1 - a0) * i / n)
        pts.append((ca - r0 * math.cos(a), cb - r0 * math.sin(a)))
    return cq.Workplane("YZ").workplane(offset=x0).polyline(pts).close().extrude(x1 - x0)


def _barrel_groove(t):
    """A shallow groove across the shoe's track. At lean t the shoe touches the barrel at pod angle t."""
    ca, cb = A, -(POD_T - A)
    a = math.radians(t)
    r = 1.0
    k = A + r - NOTCH_D
    return xcyl(ca - k * math.cos(a), cb - k * math.sin(a), r, SHOE_X0 - 0.5, SHOE_X1 + 0.5)


COVER_T = 1.0
SNAP_S = FACE_L - 9.0


def make_cover():
    hw = POD_IN_W / 2 + 0.8 - 0.15
    c = pod_box(-hw, hw, A - 0.25, FACE_L - 0.95, POD_T - COVER_T, POD_T)
    for sx in (-1, 1):
        for s in (SNAP_S, A + 6.0):
            xa, xb = sorted((sx * hw, sx * (hw + 0.3)))
            c = c.union(pod_box(xa, xb, s - 2.0, s + 2.0, POD_T - COVER_T + 0.25, POD_T - 0.25))
    c = c.cut(pod_box(-4, 4, FACE_L - 2.4, FACE_L - 0.9, POD_T - 0.5, POD_T + 1))   # nail notch
    return c


# ================================================================ base
PROFILE = [(0, 0), (0, BASE_H), (Y_SLOPE0, BASE_H), (Y_SLOPE1, TOP_H), (END, TOP_H), (END, 0)]
RADII = [2.5, 3.0, 0.0, 6.0, 6.0, 2.5]


def _solid(pts, radii, x0, x1):
    s = yz_poly(pts, x0, x1)
    for (y, z), r in zip(pts, radii):
        if r < 0.3:
            continue
        sel = cq.selectors.BoxSelector((x0 - 1, y - 0.3, z - 0.3), (x1 + 1, y + 0.3, z + 0.3), boundingbox=False)
        try:
            s = s.edges(sel).fillet(r)
        except Exception:
            pass
    return s


def inset_profile(d):
    from shapely.geometry import Polygon
    inner = Polygon(PROFILE).buffer(-d, join_style=2, mitre_limit=10)
    return list(inner.exterior.coords)[:-1]


ROUND = 3.0          # outside corner radius of the base outline


def outline(with_ear=False):
    """Base side outline (Y, Z) as a smooth polygon. The side walls also carry the hinge ear,
    blended into the back block so each side reads as one shoulder."""
    from shapely.geometry import Polygon, Point, MultiPoint
    from shapely.ops import unary_union
    poly = Polygon(PROFILE)
    if with_ear:
        disc = Point(Y_AX, Z_AX).buffer(EAR_R, 64)
        web = MultiPoint(list(disc.exterior.coords) + [(Y_SLOPE1 + 6.0, TOP_H), (Y_SLOPE1 + 6.0, BASE_H), (Y_AX, BASE_H)]).convex_hull
        poly = unary_union([poly, disc, web])
        poly = poly.buffer(4.0, 48).buffer(-4.0, 48)        # soften the inside corners
    poly = poly.buffer(-ROUND, 48).buffer(ROUND, 48)        # round the outside corners
    return list(poly.exterior.coords)[:-1]


def make_base_solid(x0, x1, with_ear=False):
    return yz_poly(outline(with_ear), x0, x1)


BOSSES = None   # set below once the layout is known


def make_shell():
    s = make_base_solid(-XI - 0.01, XI).union(make_base_solid(-BASE_W / 2, -XI, True))
    s = s.faces("<X").edges().chamfer(1.2) if False else s
    s = s.cut(yz_poly(inset_profile(WALL), -XI, XI + 1))
    # key well under the deck
    s = s.union(box(-XI - 0.01, XI, WALL, WELL_END, PLATE_BOT, BASE_H - WALL + 0.01))
    s = s.cut(cq.Workplane("XY").workplane(offset=PLATE_TOP).center(0, KEY_CY).rect(OPEN_W, OPEN_L)
              .extrude(BASE_H - PLATE_TOP + 1).edges("|Z").fillet(CAP_R + CAP_CLR))
    s = s.cut(box(-SW_CUT / 2, SW_CUT / 2, KEY_CY - SW_CUT / 2, KEY_CY + SW_CUT / 2, PLATE_BOT - 1, PLATE_TOP + 0.01))
    # cradle under the barrel: a curved floor, cut to clear the barrel at every angle
    rc = A + CRADLE_CLR
    ring = xcyl(Y_AX, Z_AX, rc + CRADLE_T, -XI - 0.01, XI).intersect(make_base_solid(-XI - 0.01, XI))
    s = s.union(ring)
    s = s.cut(xcyl(Y_AX, Z_AX, rc, -XI, XI + 1))
    # the deck and slope must not stand inside the pod's sweep either
    for t in [TILT_MIN + i * (TILT_MAX - TILT_MIN) / 14 for i in range(15)]:
        s = s.cut(to_world(pod_envelope(0.4), t))
    # cable opening in the cradle (lid side)
    s = s.cut(sector(Y_AX, Z_AX, rc - 0.5, rc + CRADLE_T + 1.0, -60, 60, WIRE_X[0], WIRE_X[1]))
    # shoe pocket: a column from the floor up to the cradle, on the closed side beside the battery
    zc = Z_AX - A                                # lowest point of the barrel
    col = box(-XI - 0.01, -BAT_W / 2 - 0.3, Y_AX - SHOE_LEN / 2 - 1.2, Y_AX + SHOE_LEN / 2 + 1.2, WALL - 0.01, zc - 0.5)
    s = s.union(col)
    s = s.cut(box(SHOE_X0, SHOE_X1, Y_AX - SHOE_LEN / 2 - SHOE_CLR, Y_AX + SHOE_LEN / 2 + SHOE_CLR,
                  zc - SHOE_H - SPRING_SET, zc + 2.0))
    # pivot hole (blind) in the closed side wall
    s = s.cut(xcyl(Y_AX, Z_AX, HOLE_R, -XI - PIN_L - 0.2, -XI + 0.01))
    # battery stops: low ribs at both ends
    s = s.union(box(-BAT_W / 2, BAT_W / 2, BAT_Y0 - 1.0, BAT_Y0 - 0.2, WALL - 0.01, WALL + 0.9))
    # XIAO seat: front stop, tape pad, side guide (same as v4)
    s = s.union(box(-XI - 0.01, XIAO_W / 2 + 0.6, XIAO_Y0 - 1.4, XIAO_Y0 - 0.2, WALL - 0.01, XIAO_Z1 + 0.8))
    h = XIAO_STAND
    pad = (cq.Workplane("XZ").workplane(offset=-(XIAO_Y0 + 3.0))
           .polyline([(-5.0 - h, WALL - 0.01), (-5.0, XIAO_Z0), (5.0, XIAO_Z0), (5.0, WALL - 0.01)]).close().extrude(-8.0))
    s = s.union(pad)
    s = s.union(box(-XI - 0.01, -XIAO_W / 2 - 0.25, XIAO_Y0, XIAO_Y0 + 8.0, WALL - 0.01, XIAO_Z1 + 1.3))
    # lid screw bosses
    for (y, z, r, xa) in BOSSES:
        s = s.union(xcyl(y, z, r, xa, XI))
        if xa > -XI:   # a short boss: tie it to the floor or the top wall
            s = s.union(box(xa, XI, y - 1.2, y + 1.2, WALL - 0.01, z) if z < TOP_H / 2 else
                        box(xa, XI, y - 1.2, y + 1.2, z, TOP_H - WALL + 0.01))
        s = s.cut(xcyl(y, z, PILOT_R, XI - 14.0, XI + 1))
    # four shallow pockets under the floor for stick-on rubber feet (3M Bumpon SJ5302, 7.9 x 2.2)
    for fx in (-BASE_W / 2 + 6.5, XI - 3.5):
        for fy in (7.0, END - 7.0):
            s = s.cut(cq.Workplane("XY").workplane(offset=-1).center(fx, fy).circle(FOOT_R).extrude(1 + FOOT_D))
    # USB-C opening
    uz = XIAO_Z1 + USB_T / 2
    s = s.cut(cq.Workplane("XZ").workplane(offset=-(END + 1)).center(0, uz).rect(*USB_HOLE).extrude(WALL + 2)
              .edges("|Y").fillet(2.2))
    return s


def make_lid():
    lid = make_base_solid(XI, BASE_W / 2, True)
    lid = lid.cut(xcyl(Y_AX, Z_AX, HOLE_R, XI - 0.01, XI + PIN_L + 0.2))
    lid = lid.union(box(XIAO_W / 2 + 0.25, XI + 0.01, XIAO_Y0, XIAO_Y0 + 8.0, WALL + 0.4, XIAO_Z1 + 1.3))
    for (y, z, r, xa) in BOSSES:
        lid = lid.cut(xcyl(y, z, LID_HOLE_R, XI - 1, BASE_W / 2 + 1))
    return lid


def pod_envelope(grow=0.0):
    """The pod's outer shape (without pins), grown a little in profile, for sweep cuts and checks."""
    hw = min(POD_W / 2 + grow, XI - 0.05)
    pts = _pod_profile(-grow) if grow else _pod_profile()
    return cq.Workplane("YZ").workplane(offset=-hw).polyline(pts).close().extrude(2 * hw)


def make_shoe():
    zc = Z_AX - A
    w0, w1 = SHOE_X0 + SHOE_CLR, SHOE_X1 - SHOE_CLR
    sh = box(w0, w1, Y_AX - SHOE_LEN / 2, Y_AX + SHOE_LEN / 2, zc - SHOE_H, zc - 0.8)
    nose = xcyl(Y_AX, zc - 0.8, 0.8, w0, w1).union(box(w0, w1, Y_AX - 0.8, Y_AX + 0.8, zc - 1.6, zc - 0.8))
    sh = sh.union(nose)
    sh = sh.cut(cq.Workplane("XY").workplane(offset=zc - SHOE_H - 0.01).center((w0 + w1) / 2, Y_AX).circle(1.35).extrude(1.6))
    return sh


def make_keycap(pressed=False, legs=True):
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


def pod_parts():
    """Screen parts in pod-local coords."""
    p = {}
    m0 = BORDER_BOT + MOD_FIT / 2
    p["screen glass + board"] = pod_box(-MOD_W / 2, MOD_W / 2, m0, m0 + MOD_L, POD_FRONT, POD_FRONT + MOD_T)
    p["screen plug + wires zone"] = pod_box(-MOD_W / 2, MOD_W / 2, PLUG_S[0], PLUG_S[1], POD_FRONT + MOD_T, POD_FRONT + MOD_T + MOD_CONN)
    for nm, sx in (("L", -1), ("R", 1)):
        xa, xb = sorted((sx * MOD_W / 2, sx * (MOD_W / 2 + 2.8)))
        p[f"plug overhang + wire bend {nm}"] = pod_box(xa, xb, PLUG_S[0] + 0.3, PLUG_S[1] - 0.3, POD_FRONT + MOD_T, POD_FRONT + MOD_T + MOD_CONN)
    return p


def base_parts():
    p = {}
    p["battery"] = box(-BAT_W / 2, BAT_W / 2, BAT_Y0, BAT_Y0 + BAT_L, WALL, WALL + BAT_T)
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
    zc = Z_AX - A
    sx0 = (SHOE_X0 + SHOE_X1) / 2
    p["spring (installed)"] = (cq.Workplane("XY").workplane(offset=zc - SHOE_H - SPRING_SET).center(sx0, Y_AX)
                               .circle(1.6).extrude(SPRING_SET + 1.6 - 0.01).cut(
                               cq.Workplane("XY").workplane(offset=zc - SHOE_H - SPRING_SET - 1).center(sx0, Y_AX).circle(1.1).extrude(20)))
    return p


# lid screw bosses: (y, z, r, x where the boss starts)
BOSSES = [(WALL + 3.2, WALL + 3.2, 3.3, -XI - 0.01),                       # front, full width, ahead of the switch
          (Y_AX + 10.5, WALL + 3.4 - 0.2, 3.2, BAT_W / 2 + 0.6),             # beside the battery, lid side, on the floor
          (END - WALL - 3.8, WALL + 3.4 - 0.2, 3.4, XIAO_W / 2 + 0.6),       # back bottom, lid side of the XIAO
          (END - WALL - 3.8, TOP_H - WALL - 3.4 + 0.2, 3.4, XIAO_W / 2 + 0.6)]  # back top, lid side of the plugs


def export_stl(shape, path, tol=0.01):
    cq.exporters.export(shape, path, tolerance=tol, angularTolerance=0.05)
    import trimesh
    m = trimesh.load(path)
    m.merge_vertices(digits_vertex=4)
    trimesh.repair.fill_holes(m); trimesh.repair.fix_normals(m)
    m.export(path)
    return m.is_watertight, [round(float(v), 1) for v in m.extents]


def summary():
    top_front = Z_AX + _rel(FACE_L, 0, TILT_MIN)[1]
    return dict(W=BASE_W, END=END, Y_AX=Y_AX, Z_AX=Z_AX, XIAO_Y0=XIAO_Y0, TOP_H=TOP_H,
                height_at_min=round(max(top_front, Z_AX + _rel(FACE_L, POD_T, TILT_MIN)[1]), 1),
                height_at_30=round(Z_AX + max(_rel(FACE_L, 0, 30)[1], _rel(FACE_L, POD_T, 30)[1]), 1),
                slope_deg=round(math.degrees(math.atan(SLOPE)), 1))




# ================================================================ hinge test piece (print this first)
COUPON_Y = (Y_AX - 13.0, Y_AX + 13.5)
ARM_HOLE = 60.0          # hang nickels this far from the hinge axis


def make_coupon():
    """A slice of the base around the hinge, the matching slice of the lid, and a pod stub with an arm."""
    clip = box(-BASE_W, BASE_W, COUPON_Y[0], COUPON_Y[1], -1, Z_AX + EAR_R + 2)
    base = make_shell().intersect(clip)
    # a front post for the coupon lid's second screw
    yb, zb = COUPON_Y[0] + 3.6, WALL + 3.2
    base = base.union(xcyl(yb, zb, 3.2, BAT_W / 2 + 0.6, XI)).union(box(BAT_W / 2 + 0.6, XI, yb - 1.2, yb + 1.2, WALL - 0.01, zb))
    base = base.cut(xcyl(yb, zb, PILOT_R, XI - 14.0, XI + 1))
    lid = make_lid().intersect(clip).cut(xcyl(yb, zb, LID_HOLE_R, XI - 1, BASE_W / 2 + 1))
    stub = make_pod().intersect(pod_box(-BASE_W, BASE_W, -1, 16.0, -1, POD_T + 3))
    arm = pod_box(-4.0, 4.0, 1.0, A + ARM_HOLE + 6.0, 0.0, 3.0)
    arm = arm.cut(xcyl(A + ARM_HOLE, -1.5, 1.1, -5, 5).rotate((0, A + ARM_HOLE, -1.5), (0, A + ARM_HOLE + 1, -1.5), 90)) if False else arm
    hole = cq.Workplane("XY").workplane(offset=-4).center(0, A + ARM_HOLE).circle(1.2).extrude(8)
    stub = stub.union(arm).cut(hole)
    return base, lid, stub


def make_shims():
    """Spacers that go under the spring to add preload: 0.5, 1.0 and 1.5 thick."""
    w, l = SHOE_X1 - SHOE_X0 - 0.3, SHOE_LEN + 2 * SHOE_CLR - 0.3
    out = None
    for i, t in enumerate((0.5, 1.0, 1.5)):
        b = box(i * 7.0, i * 7.0 + w, 0, l, 0, t)
        out = b if out is None else out.union(b)
    return out


def print_ears(x0, x1, pts):
    """Thin anti-warp discs at the outline's corners (snap off after printing), as in v4."""
    e = None
    for (y, z) in pts:
        d = xcyl(y, z, 6.0, x0, x1)
        e = d if e is None else e.union(d)
    return e


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    corners = [(0, 0), (END, 0), (END, TOP_H), (0, BASE_H)]
    shell = make_shell().union(print_ears(-BASE_W / 2, -BASE_W / 2 + 0.4, corners))
    lid = make_lid().union(print_ears(BASE_W / 2 - 0.4, BASE_W / 2, corners))
    pod, cover = make_pod(), make_cover()
    # print orientations
    jobs = {
        "nod_v5_shell": shell.rotate((0, 0, 0), (0, 1, 0), -90).translate((0, 0, BASE_W / 2)),     # closed side down
        "nod_v5_lid": lid.rotate((0, 0, 0), (0, 1, 0), 90).translate((0, 0, BASE_W / 2)),           # outside face down
        "nod_v5_pod": pod.rotate((0, 0, 0), (0, 1, 0), 180),                                       # glass side down
        "nod_v5_cover": cover.translate((0, 0, POD_T)),                                             # outside face down
        "nod_v5_shoe": make_shoe().translate((0, 0, -(Z_AX - A - SHOE_H))),
        "nod_v5_spring_shims": make_shims(),
    }
    cb, cl, cs = make_coupon()
    jobs["hinge_test_base"] = cb.rotate((0, 0, 0), (0, 1, 0), -90).translate((0, 0, BASE_W / 2))
    jobs["hinge_test_lid"] = cl.rotate((0, 0, 0), (0, 1, 0), 90).translate((0, 0, BASE_W / 2))
    jobs["hinge_test_pod"] = cs.rotate((0, 0, 0), (0, 1, 0), 180)
    for k, v in jobs.items():
        print(k, export_stl(v, os.path.join(OUT, k + ".stl")))
    t = TILT_SHOW
    asm = (cq.Assembly(name="nod_v5")
           .add(make_shell(), name="shell", color=cq.Color(0.12, 0.12, 0.13))
           .add(make_lid(), name="lid", color=cq.Color(0.2, 0.2, 0.22))
           .add(to_world(pod, t), name="pod", color=cq.Color(0.12, 0.12, 0.13))
           .add(to_world(cover, t), name="cover", color=cq.Color(0.2, 0.2, 0.22))
           .add(make_shoe(), name="shoe", color=cq.Color(0.85, 0.47, 0.34))
           .add(make_keycap(), name="keycap", color=cq.Color(0.85, 0.47, 0.34)))
    for k, v in pod_parts().items():
        asm.add(to_world(v, t), name=k.replace(" ", "_").replace("+", "and"), color=cq.Color(0.4, 0.6, 0.8))
    for k, v in base_parts().items():
        asm.add(v, name=k.replace(" ", "_").replace("+", "and").replace("(", "").replace(")", ""), color=cq.Color(0.4, 0.6, 0.8))
    asm.save(os.path.join(OUT, "nod_v5_assembly.step"))
    print(summary())
