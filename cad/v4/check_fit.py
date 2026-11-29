"""Fit check for the Nod desk wedge: every part block against the shell, the lid, and each other."""
import itertools, cadquery as cq
import nod_desk as n

shell, lid = n.make_shell(), n.make_lid()
P = n.parts()
cap, cap_down = n.make_keycap(legs=False), n.make_keycap(pressed=True, legs=False)
vol = lambda a, b: a.intersect(b).val().Volume()
fails = 0
print("== parts against the case")
for k, v in P.items():
    a, b = vol(v, shell), vol(v, lid)
    ok = a < 0.01 and b < 0.01
    fails += not ok
    print(f"  {'ok   ' if ok else 'CLASH'} {k:28s} shell {a:6.2f}  lid {b:6.2f}")
print("== parts against each other")
touch_ok = {frozenset(("switch top", "switch body"))}
for (ka, va), (kb, vb) in itertools.combinations(P.items(), 2):
    x = vol(va, vb)
    if x > 0.01:
        fails += 1; print(f"  CLASH {ka} x {kb}: {x:.2f} mm3")
print("== keycap")
for name, c in (("at rest", cap), ("pressed 3 mm", cap_down)):
    a = vol(c, shell); b = vol(c, P["switch top"])
    ok = a < 0.01 and b < 0.01; fails += not ok
    print(f"  {'ok   ' if ok else 'CLASH'} cap {name}: shell {a:.2f}, switch housing {b:.2f}")
print("== shell x lid overlap:", round(vol(shell, lid), 3))
# free room for the cable slack: cavity minus everything in it
cav = n.cavity(n.XC, n.XO).cut(shell).cut(lid)
for v in P.values(): cav = cav.cut(v)
free = cav.val().Volume() / 1000
wire = 8 * 3.1416 * (1.3 / 2) ** 2 * 200 / 1000
print(f"== free room inside: {free:.1f} cm3; the screen cable's 8 wires at 20 cm are {wire:.1f} cm3 of wire")
# clearances worth knowing
print("== clearances")
print("  switch pin tips to floor:", round(n.PLATE_TOP - 2.2 - n.SW_PINS - n.WALL, 2))
print("  pressed cap skirt to plate:", round((n.BASE_H + n.CAP_PROUD - n.CAP_TOP_T - n.CAP_SKIRT_D - n.TRAVEL) - n.PLATE_TOP, 2))
print("  side gap beside the screen board:", round(n.XO - n.MOD_W / 2, 2))
print("FAILS", fails)
