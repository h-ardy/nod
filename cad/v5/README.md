# Nod v5a: screen on a hinge

The screen sits in its own pod and tilts from 15 to 50 degrees back from upright. It holds anywhere in that range, and clicks lightly at 22, 30 and 40. Nothing needs a tension screw. A small steel spring pushes a printed shoe up against the rounded bottom of the pod, and the spring sets the friction. At 50 degrees the pod rests on the back slope of the base.

Everything else lives in the base. The key is in front, the battery lies flat on the floor behind the switch, and the XIAO sits flat at the back with its header pins up so the Dupont plugs push on, the same as v4. USB-C comes out the back. The right side is a screw-on lid, also the same as v4, and it holds the pod's right pin.

Size: 36.0 wide, 84.5 front to back, 63.2 tall with the screen at 30 degrees (65.9 at 15). v4 was 30.8 x 80.4 x 59.8.

## Print the hinge test first

`hinge_test_base.stl`, `hinge_test_lid.stl` and `hinge_test_pod.stl` are a slice of the real hinge with a long arm. They print in under an hour and let you set the spring force before printing the whole case.

1. Put the spring in the shoe pocket, then the shoe (rounded nose up).
2. Push the pod's left pin into the base, pressing the shoe down with the barrel. Screw the test lid on with two M4 screws.
3. Set the arm at 30 degrees. Hang US nickels (5.0 g each) from the hole, 60 mm from the hinge, with a paper clip. At 30 degrees each nickel adds about 1.5 N·mm.
4. The goal is for the arm to hold 5 nickels and slip somewhere between 6 and 8. That is about 8 to 12 N·mm.
   - It slips too early: put a shim under the spring (`nod_v5_spring_shims.stl` has 0.5, 1.0 and 1.5 mm).
   - It holds more than 9: use a lighter spring, or take shims out.
5. Leave it at an angle overnight and check that it hasn't moved. Then print the case and use the same spring and shims.

Why that number: the pod weighs about 19 g, and the hinge sits close under its center of weight, so gravity only pulls with 0.5 to 2.2 N·mm. 8 to 12 holds it with at least 3.5x margin. The whole device is only about 68 g, so a stiffer hinge would make the base slide or tip when you push the screen with one finger. These are estimates from the model, not measurements.

## Buy

| Part | Spec | About |
|---|---|---|
| Compression springs | 0.4 mm wire, 3 mm outside diameter, 10 mm long (sold as "0.4 x 3 x 10 mm"). One goes in the case, the rest are spares and test springs. | about $10 for a pack |
| Stick-on rubber feet | 3M Bumpon SJ5302 (7.9 mm x 2.2 mm) or any 8 mm clear bumper. The base has four shallow pockets for them. | $10 for 80 |

Already on hand from v4: 4 M4 screws (8 to 18 mm) for the lid, foam tape, and the electronics.

If the 0.4 x 3 x 10 spring is too stiff, the next size down is 0.3 mm wire with the same outside diameter and length.

## Files

| File | What it is |
|---|---|
| `nod_v5_shell.stl` | The base. Closed side on the bed, no supports. Has the anti-warp discs from v4; snap them off. |
| `nod_v5_lid.stl` | The base's side lid. Outside face on the bed. |
| `nod_v5_pod.stl` | The screen pod. Glass side on the bed. |
| `nod_v5_cover.stl` | The pod's back cover. Outside face on the bed. |
| `nod_v5_shoe.stl` | The brake shoe. Rounded nose up. Tiny: print it with a brim, or print three and keep the best. |
| `nod_v5_spring_shims.stl` | Spacers that go under the spring: 0.5, 1.0, 1.5 mm. |
| `hinge_test_*.stl` | The test piece above. |
| `nod_v5_assembly.step` | Everything in place at 30 degrees. |
| `nod_v5.py` | The model. Every size is a named number near the top. `NOD_TILT=40 python3 nod_v5.py` changes the angle in the STEP. |
| `nod_v5a_cable_test.mp4`, `nod_v5a_cable_graphs.png`, `nod_v5a_cable_slack.png` | The screen cable simulation: video with live graphs, and the stills. |
| `cable_sim/` | The simulation code (`cable2d.py` is the solver; `README` inside says how to rerun it). |
| `check_fit_v5.py`, `fit_report.txt` | The fit check: every part against the base and the pod, and the pod at eight angles from 15 to 50. No clashes. |

PLA is fine for a first print. For the one you keep, print the pod and the shoe in PETG: PLA slowly deforms under steady load, and the shoe and the pod's barrel rub against each other.

## Put it together

1. Solder the headers, battery and key wire to the XIAO, as in v4.
2. Snap the switch into the plate, solder its two wires, and press the keycap on.
3. Screen: lay it in the pod, glass toward the window, between the two end ledges, and hold it with foam tape. Plug in the screen cable. Gather the 8 wires into one loose bundle, run it down the right half of the pod behind the board, and out through the slot in the rounded bottom. Put a short strip of Kapton tape over the bundle just below the plug so the wires can't bend right at the crimps. Snap the back cover on.
4. Drop the spring (and any shims from the test) into the pocket in the cradle, then the shoe, nose up.
5. Lay the base on its closed side. Feed the screen cable through the opening in the cradle. Push the pod's left pin into its hole, pressing the shoe down with the pod's rounded bottom.
6. Slide the battery in flat on the floor behind the switch. Stick the XIAO on its pad, USB-C toward the back hole.
7. Set the screen cable's slack (see "Screen cable" below): tilt the screen all the way back onto the back slope, pull the cable gently from below until the wires just go straight, then push about 1 mm back up into the slot. Tape the bundle flat on top of the battery 12.5 mm behind the center of the pivot pin (about 7 mm in from the battery's back end), heading back toward the XIAO.
8. Push the screen plugs and the key wire onto the pins (table below). Coil the extra cable beside the battery, on the lid side.
9. Close the lid. Its hole takes the pod's right pin. 4 M4 screws.
10. Stick the four rubber feet into the pockets underneath.

## Screen cable

The cable was tested in a simulation before printing: the 8 wires modelled as one bundle running through the real v5a parts while the screen swings 30 to 15 to 50 and back to 30, twice. The copper strands bend past their yield point (annealed copper, about 69 MPa), so they take a set instead of springing back. The PVC insulation is the springy part. `nod_v5a_cable_test.mp4` shows the run with the forces drawn live; `nod_v5a_cable_graphs.png` and `nod_v5a_cable_slack.png` are the stills.

With the steps above (taped 12.5 mm behind the pivot, about 23 mm of free cable between the two tapes, set at the 50 degree stop):

| What | Result | Compare with |
|---|---|---|
| Force on the screen plug | 0.3 to 0.65 N, and it pushes the plug in, never pulls it out | A PH-compatible 8-pin plug is rated 8.8 N minimum pull-out after 30 plug-ins. The PH plug has no latch, only friction. |
| Cable torque on the screen | -4.5 to +0.9 N·mm | Hinge brake 8 to 12 N·mm |
| Pinching between the pod and the base | none at any angle | |
| Tightest bend | 5.9 to 6.5 mm radius, just under the hinge | 7.2 mm (6 wire diameters) minimum, 12 mm (10) for long life |

The slack matters more than anything else. Less than about 22.5 mm and the cable pulls on the plug at 50 degrees and pushes the screen with up to 12 N·mm, enough to beat the brake. More than about 25 mm and the loop under the hinge folds tighter and starts pushing the screen back. Hence the "snug, then 1 mm back" step. Don't tape or twist the free part of the bundle tight: the wires need to slide against each other, or it gets several times stiffer.

The numbers depend on how stiff the insulation is, which isn't on any spec sheet. Softer PVC (10 MPa) gives at most 2.8 N·mm on the screen; stiff PVC (60 MPa) gives up to 8.5 N·mm and 1.3 N on the plug. If your cable feels stiff, set the hinge near the top of its range (10 to 12 N·mm: on the test piece it should slip at 7 or 8 nickels, not 6).

The bend under the hinge is the weak spot. About 6 mm is 5 wire diameters, under the usual guidance for wire that flexes. The cause is room: the battery top is only about 6 mm below the barrel, and the cable has to turn back toward the XIAO there. It's fine for a prototype that gets tilted now and then. If a screen wire ever breaks, it will be under the hinge or right at the plug. Moving the slot to the lid side, so the cable could drop beside the battery, was also simulated and came out worse: the cable caught on the barrel and pushed the screen with about 20 N·mm.

The simulation is in `cable_sim/`. It is 2D (the bundle stays in the plane of the slot), frictionless, quasi-static, and uses wire data from a UL1007 28 AWG spec sheet (1.20 mm outside, 7 strands of 0.127 mm), because the Waveshare cable's gauge isn't published.

## Wiring

Same as v4.

| XIAO pin | Goes to |
|---|---|
| D0 | key |
| D1 | screen CS |
| D2 | screen DC |
| D3 | screen RST |
| D6 | screen BL |
| D8 | screen CLK |
| D10 | screen DIN |
| 3V3 | screen VCC |
| GND | screen GND |
| BAT+ / BAT- pads | battery red / black |

The key's second wire goes to the BAT- pad.

## Measure before printing

The same four as v4: how far the screen plug sticks out past the board edge (2.8 allowed), screen thickness (`MOD_T` 3.6) and plug standoff (`MOD_CONN` 5.6), Dupont length (14.0), and `PIN_END` (2.88). Plus the spring you bought: if it isn't about 10 mm long, change `SPRING_SET` (now 7.0, the installed length) to about 3 mm less than its free length.

## Known limits of v5a

- The hinge pins are printed. If they wear loose, the next version can switch to a 3 mm steel pin.
- The detent grooves are 0.35 deep. That is a guess, and the test piece is where to judge it.
- The back cover snaps in with 0.3 mm bumps. If it's loose, a strip of foam tape holds it.
- The screen cable bends to about 6 mm radius under the hinge (see "Screen cable"). That is under the usual guidance for wire that flexes, so check those wires on the prototype.
- The case grew 5 mm wider, 4 mm longer and about 3 to 6 mm taller than v4, because the battery had to move from behind the screen into the base.
