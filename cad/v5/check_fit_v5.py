"""Fit check for Nod v5a: base parts in the base, screen parts in the pod, and the pod swept through its whole tilt range."""
import itertools, time, cadquery as cq
import nod_v5 as n

t0 = time.time()
shell, lid, shoe, cover = n.make_shell(), n.make_lid(), n.make_shoe(), n.make_cover()
pod = n.make_pod()
print(f"built in {time.time()-t0:.0f}s", n.summary())
vol = lambda a, b: a.intersect(b).val().Volume()
fails = 0
def report(ok, msg):
    global fails
    fails += not ok
    print(f"  {'ok   ' if ok else 'CLASH'} {msg}")

print("== base parts against the base")
BP = n.base_parts()
for k, v in BP.items():
    a, b = vol(v, shell), vol(v, lid)
    report(a < 0.01 and b < 0.01, f"{k:24s} shell {a:6.2f}  lid {b:6.2f}")
print("== base parts against each other")
for (ka, va), (kb, vb) in itertools.combinations(BP.items(), 2):
    x = vol(va, vb)
    if x > 0.01 and frozenset((ka, kb)) != frozenset(("switch top", "switch body")):
        report(False, f"{ka} x {kb}: {x:.2f}")
print("== screen parts against the pod and cover")
PP = n.pod_parts()
for k, v in PP.items():
    a, b = vol(v, pod), vol(v, cover)
    report(a < 0.01 and b < 0.01, f"{k:30s} pod {a:6.2f}  cover {b:6.2f}")
report(vol(pod, cover) < 0.01, f"pod x cover {vol(pod, cover):.3f}")
print("== shell x lid", round(vol(shell, lid), 3), " shoe x shell", round(vol(shoe, shell), 3))
cap, cap_dn = n.make_keycap(legs=False), n.make_keycap(pressed=True, legs=False)
print("== the pod through its range")
angles = [n.TILT_MIN + i * (n.TILT_MAX - n.TILT_MIN) / 7 for i in range(8)]
for t in angles:
    P = n.to_world(pod, t); C = n.to_world(cover, t)
    hits = []
    for name, other in (("shell", shell), ("lid", lid), ("shoe", shoe), ("keycap", cap), ("keycap pressed", cap_dn)):
        for pn, part in (("pod", P), ("cover", C)):
            x = vol(part, other)
            lim = 0.05 if name == "shoe" else 0.01
            if x > lim:
                hits.append(f"{pn} x {name} {x:.2f}")
    for k, v in BP.items():
        x = vol(P, v) + vol(C, v)
        if x > 0.01:
            hits.append(f"pod x {k} {x:.2f}")
    report(not hits, f"tilt {t:5.1f}: " + (", ".join(hits) if hits else "clear"))
print("FAILS", fails)
