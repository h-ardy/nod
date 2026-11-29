# Nod desk case (v4)

The key faces up on a low base and the screen leans back 30 degrees behind it. The XIAO lies flat at the back with its header pins pointing up, so the screen cable's plugs push straight on. USB-C comes out the back. The right side is a screw-on lid.

Size: 30.8 wide, 80.4 front to back, 59.8 tall (mm). Walls are 2.4.

## Files

| File | What it is |
|---|---|
| `nod_desk_v4.3mf` | Bambu Studio project with both parts placed and the cold-garage settings (75 C bed, 6 mm outer brim, slow first layer). Open this to print. |
| `nod_desk_shell.stl` | The case. Already in print orientation: closed side on the bed, open side up. No supports. |
| `nod_desk_lid.stl` | The side lid. Outside face on the bed. |
| `nod_desk_assembly.step` | Case, lid, keycap and every part in place. |
| `nod_desk.py` | The model. Every size is a named number near the top. |
| `check_fit.py`, `fit_report.txt` | The fit check and its last result (no clashes). |
| `render_*.png` | Front, back, and the inside with the lid off. |

The keycap is the same 21 x 24 one as before: `cad/print/nod_keycap_fdm_leg*.stl`.

Both STLs have thin 0.4 mm discs at four corners to stop warping. Snap them off after printing.

## Where the part sizes come from

- Screen: Waveshare 1.47in LCD Module. Board 22.0 x 38.5, display 17.39 x 32.35, PH2.0 8-pin plug (Waveshare). A retailer lists it as 9 mm thick overall; the model allows 9.2.
- Key switch: Kailh Choc v1, from the KiSwitch 3D model. 15 x 15 flange, plate top 2.2 above the switch bottom, stem 5.85 above the plate, pins 2.95, travel 3.0.
- XIAO nRF52840: 21 x 17.8 board, pin rows 15.24 apart, USB-C 1.5 past the board edge (Seeed footprint).
- Header pins: 2.54 plastic, 6.0 pin above it, 3.0 below. Dupont housings: 2.6 x 14.0.
- Battery: Adafruit 2750, 36 x 19.6 x 5.2, modelled as 36 x 20 x 5.6.

## Measure before printing

1. How far the screen's plug and wires stick out past the board edge. The model allows 2.8 mm on either side (2.0 of gap plus a 1.0 pocket in each side wall; `PLUG_RELIEF`).
1. Screen thickness, glass plus board (`MOD_T`, now 3.6) and how far the plug stands off the board (`MOD_CONN`, now 5.6).
2. Your Dupont plug length (`DUPONT_L`, now 14.0).
3. Where the XIAO's first pin sits from the end of the board (`PIN_END`, now 2.88).

Change the number in `nod_desk.py`, then run `python3 check_fit.py` and `python3 nod_desk.py`.

## Wiring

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

The XIAO has one GND pin and the screen uses it. Solder the key's second wire to the BAT- pad, next to the battery's black wire.

The screen cable stays at its full 20 cm. There is about 34 cm3 of free room behind the battery for the slack.

## Putting it together

1. Solder the headers to the XIAO with the long pins on the chip side. Solder the battery to BAT+ and BAT-, and a thin wire from BAT- for the key.
2. Snap the switch into the plate from the top, solder two wires to its pins, press the keycap on.
3. Lay the case on its closed side. Lower the screen in, glass toward the window, between the two end ledges. Hold it with a strip of foam tape.
4. Slide the battery into the tray behind the screen.
5. Stick the XIAO on its pad with double-sided foam tape, USB-C toward the hole in the back wall.
6. Push the screen plugs and the key wire onto the pins (table above). Tuck the slack behind the battery.
7. Close the lid with 4 M4 screws, 8 to 18 mm long. They cut their own thread in the 3.6 mm holes, so turn them in slowly the first time.

The reset button can only be reached with the lid off.
