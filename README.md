# Nod: build and software guide

Try the working demo: https://h-ardy.github.io/nod/ (click the key, or press Space)

Nod is a 1 x 1 x 3 in key with a screen. Your AI agents and `git push` send approval requests to it over Bluetooth. Requests fall down the screen like piano tiles; the key under a lane answers the tile sitting on the line. You can start a long Claude Code run, walk away, and approve from the key when it lights up.

```
Claude Code CLI ──PermissionRequest hook──┐
git push ─────────pre-push hook───────────┤
other MCP chat apps ─nod MCP server───────┼──> nod daemon (laptop) ──Bluetooth──┐
anything else ────`nod ask` CLI───────────┘    127.0.0.1, token required        ├──> key 1, key 2, key 3 ...
Claude desktop app (Code Desktop, Cowork) ── Hardware Buddy Bluetooth bridge ───┘
```

Each key holds two Bluetooth connections at once: the nod daemon and the Claude desktop app. It works out which protocol each one speaks from its first message.

### What already exists
People have built approval buttons before, so here is where Nod sits:
- Anthropic's own [claude-desktop-buddy](https://github.com/anthropics/claude-desktop-buddy) publishes the Bluetooth protocol the Claude desktop app uses for maker hardware (developer mode only, not an officially supported feature). Nod's firmware speaks it, so a key works with the desktop app with no daemon at all.
- [Claude Board](https://pypi.org/project/claude-board/) approves from a phone with hardware planned; [Gavel](https://github.com/etalli/Gavel) uses three buttons that type the answer as a USB keyboard; several M5Stack consoles exist on Hackster; OpenAI's Codex Micro macro pad was reported in July 2026.
- What Nod adds: a 1 x 1 x 3 in key with its own screen, magnetic stacking where each key is a lane, a queue that falls like piano tiles, per-source colors, git push approvals, hold-to-look (the request opens in full in the Nod Dot app on your screen), red tiles for risky commands, and one key serving the desktop app and the CLI at the same time.

## 1. Parts (one module)

| Part | Link | Price seen |
|---|---|---|
| Seeed Studio XIAO nRF52840 | https://www.seeedstudio.com/Seeed-XIAO-BLE-nRF52840-p-5201.html | $9.99 |
| Waveshare 1.47in LCD Module, 172x320, ST7789 | https://www.waveshare.com/1.47inch-lcd-module.htm | $9.99 |
| Kailh Choc v1 switches, 10-pack (red linear) | https://www.adafruit.com/product/5113 | $11.95 |
| LiPo 3.7 V 350 mAh, 36 x 19.6 x 5.2 mm, JST-PH | https://www.adafruit.com/product/2750 | $6.95 |
| 4x disc magnets 1/4 x 1/16 in N52 | https://www.kjmagnetics.com/d41-n52-neodymium-disc-magnet | $0.32 each |
| Optional key light: NeoPixel Nano 2020, 10-pack | https://www.adafruit.com/product/4684 | $3.95 |
| 1x M2 x 6 mm self-tapping screw, thin silicone wire (30 AWG), double-sided foam tape, CA glue | any hardware store | |

Rough total for one module: about $40 in parts, plus filament. Switches, magnets and LEDs come in packs, so each extra module is cheaper.

## 2. Print (case v2 files in `cad/print/v2/`, keycaps in `cad/print/`)

Case v2 (Nov 26, 2026) is 26.4 mm wide instead of 25.4 mm. The side walls are thicker so each one has a pocket next to the screen's cable plug, where the wires come out sideways. The side connector slots are gone for now, the switch hole prints open, and the lid is flat inside with no XIAO holder. The v1 files are in `cad/print/v1/`.

| File | Material | Orientation | Notes |
|---|---|---|---|
| `v2/nod_shell_v2.stl` | PETG or PLA, 0.2 mm layers, 3 walls, 20% infill | Already saved in print orientation: front (screen) face flat on the bed, open back facing up. Load it and don't rotate it. | Use a 5 mm brim. No supports. The switch hole prints open, so the plate around it starts in mid-air; if its edges sag or string, trim them with a hobby knife until the switch clips in. |
| `v2/nod_lid_v2.stl` | same | Flat, inside face up | No supports. Flat inside: the XIAO sits on foam tape. |
| `nod_keycap_fdm_leg1.20 / 1.28 / 1.35.stl` | PLA or PETG | Face down (already saved that way), no supports | Flat top (no finger dish) so the whole face sits on the bed. Printed in PLA, all three leg sizes fit the switch. Use at least 5 top layers so the inside of the cap prints solid. |
| `nod_keycap_resin_leg1.20 / 1.28.stl` | Resin | Face down | Resin prints true to size, so these use the drawing's own leg sizes. |

All parts check out with no clashes against the catalog sizes of the screen, switch, battery and XIAO (`cad/check_fit.py`). Two sizes were not published and are assumptions, so print the shell once and test fit:
- The Waveshare module's thickness and where its glass sits on the board. The window (`WIN_DY` in `nod_case.py`) assumes the glass is centred.
- Where the screen's cable plug sits. The wire pockets run from y = 40 to 64 mm up the case (`WIRE_Y0`, `WIRE_Y1`), measured from a build photo with margin.

Every dimension is a named parameter at the top of `cad/nod_case.py`. Run `python3 nod_case.py` (needs `pip install cadquery trimesh`) to regenerate the STL and STEP files.

## 3. Wire

| XIAO pin | Goes to |
|---|---|
| D8 (SCK) | screen CLK |
| D10 (MOSI) | screen DIN |
| D1 | screen CS |
| D2 | screen DC |
| D3 | screen RST |
| D6 | screen BL |
| 3V3, GND | screen VCC, GND |
| D0 | one key switch pin; the other pin to GND |
| D7 | NeoPixel DIN (optional), its VDD to 3V3, GND to GND |
| BAT+ / BAT- pads on the back | battery red / black (cut the JST plug off, insulate well) |

Case v2 has no side connectors. Charge each module with its own USB-C cable.

## 4. Assemble

1. Glue the four magnets into the side pockets. Right side: N facing out at the top, S at the bottom. Left side: S at the top, N at the bottom. Check with a second module before the glue sets.
2. Clip the switch into the plate from the front, stem slots running left to right. Push the keycap on.
3. Screen in from the back, glass against the window, held by the two stop tabs and a strip of foam tape.
4. Screen wires: run them sideways out of the plug into the wall pocket beside it, then flat down the back of the screen.
5. Battery behind the screen on foam tape. XIAO on the lid with double-sided foam tape, USB-C lined up with the bottom opening.
6. Hook the lid's bottom edge under the bottom wall, lower it, one M2 screw at the top.

## 5. Firmware

Arduino IDE: add the Seeed board package, pick **Seeed nRF52 Boards > Seeed XIAO nRF52840** (not the "mbed" one). Install the libraries Adafruit GFX, Adafruit ST7735 and ST7789, ArduinoJson (v7) and Adafruit NeoPixel. Open `firmware/nod_key/` and upload. The code lives in `nod_key.cpp`.

A prebuilt package is included: `adafruit-nrfutil dfu serial -pkg firmware/nod_key_xiao_nrf52840_dfu.zip -p <port> -b 115200 --singlebank` (built with GCC 13 rather than the board package's own compiler; the IDE route above is the safer first flash).

Screen mirror (firmware 0.2.1 and newer): plug the key into your computer by USB, open `docs/mirror.html` in Chrome or Edge (or the Screen mirror page on the Nod site) and click Connect. It shows the key's screen live, including the pairing code, so you can test and pair a key before its screen is wired. The key only sends frames while that page has the port open. Turn it off with `#define NOD_MIRROR 0`.

Charging: plug USB-C into the XIAO. The firmware sets its charger to 100 mA (the board default is 50 mA), so a 400 mAh battery fills in about 4 to 5 hours. The case fits batteries up to 20 x 36 x 7.5 mm.

Builds for that board here: 189 KB of flash, 25 KB of static RAM, plus a 110 KB frame buffer allocated at boot. It has not run on a physical board yet. The same source, unchanged, runs in the desktop simulator (section 7), where 49 checks pass.

Key behaviour:
- A tile counts only once it has landed on the dashed line, so a stray press never answers something you haven't read.
- Tap approves. Double-tap denies.
- Hold half a second to look: the Nod Dot app on your computer opens the whole request (section 6). The key and the panel show the same 3-letter code, so you know it's the same request. With the panel open, a tap approves and a double-tap denies.
- Risky tiles get a red outline and take the same controls as everything else: tap, double-tap, or hold to look. If the Nod Dot app isn't running when you hold, the key says NO SCREEN and a second hold runs it, so the key still works on its own.
- Info notes ("Done", "Waiting for you"): tap to clear.
- The screen fits 3 tiles. Extra requests wait on your computer, not the key, and the key shows "+N MORE" at the top. Each time you answer one, the next slides in. Nothing is dropped, however many sessions are asking.
- The screen goes dark after 30 s with nothing pending. Bluetooth stays connected.
- The key advertises as `Nod-XXXX` and works with any agent through the daemon. The Claude desktop app's device picker only lists names starting with "Claude", so for that app switch on desktop-app mode: hold the key while the board powers up (plug in USB or press reset) until the screen says DESKTOP APP MODE ON, about 3 s. The key then advertises as `Claude-Nod-XXXX`. Do the same again to switch back. The setting survives restarts.

Security: by default (`NOD_SECURE 1`) the key requires Bluetooth LE Secure Connections bonding, as Anthropic's protocol notes recommend, since command text travels over the radio. The first time a computer connects, the key shows a 6-digit code and your OS asks you to type it. macOS and Windows prompt automatically; on Linux, pair once with `bluetoothctl` first. Set `NOD_SECURE 0` at the top of `nod_key.cpp` to skip bonding while prototyping.

### Using a key with the Claude desktop app (Claude Code Desktop, Cowork)
1. In Claude for macOS or Windows: Help > Troubleshooting > Enable Developer Mode.
2. Turn on desktop-app mode on the key (hold it while powering up, see above).
3. Developer > Open Hardware Buddy..., click Connect, pick `Claude-Nod-XXXX`, type the code the key shows.
4. Permission prompts from desktop sessions now fall onto that key as "CLAUDE APP" tiles. A tap sends `once`, a double-tap sends `deny`. When a session stops running, a "Done" note appears.

This is enforced by the app itself, unlike the MCP chat bridge below. Per Anthropic, this Bluetooth API is for makers and developers in developer mode and isn't an officially supported product feature.

## 6. Laptop side

```
cd host && pip install -e .   # -e keeps the link to rules/default.yaml in the repo
nod pair                      # every key shows PRESS; press them left to right (stop the daemon first)
nod daemon                    # keep running (login item, launchd or systemd)
```

### Claude Code
`nod claude-settings` prints this. Merge it into `~/.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [{"hooks": [{"type": "command", "command": "nod hook claude", "timeout": 600}]}],
    "PermissionRequest": [{"hooks": [{"type": "command", "command": "nod hook claude", "timeout": 600}]}],
    "Stop": [{"hooks": [{"type": "command", "command": "nod hook claude", "timeout": 10}]}],
    "Notification": [{"matcher": "idle_prompt", "hooks": [{"type": "command", "command": "nod hook claude", "timeout": 10}]}]
  }
}
```

- **PreToolUse** fires before every tool call and checks it against Nod's rules (below). Block: Claude is told no, with the rule's name. Ask: the request goes to the key; a tap allows it, a double tap denies it, and no answer before the timeout denies it. If the daemon isn't running, you get Claude Code's own dialog instead. Anything else: the hook says nothing and Claude Code's own permissions apply. Every call is written to the event log, `~/.nod/log/YYYY-MM-DD.jsonl`, with the rule that matched and the key's answer. The format is in `spec/formats.md`; each line carries the hash of the one before it, so a changed or missing line shows.
- **PermissionRequest** fires only when Claude Code would otherwise show you its permission dialog. The hook waits for the key and answers allow or deny. If the key is off, times out (9 min) or the daemon isn't running, the hook prints nothing and you get the normal dialog. Nothing is ever approved by default.
- **Stop** puts a "Done" note on the key when a turn finishes, so you know to come back.
- **Notification / idle_prompt** puts "Waiting for you" on the key.

### Rules
The starter rules live in `rules/default.yaml`. They block `rm -rf` on `/` or `~`, and ask before writing outside the project, reading `.env`, `*.pem` or `~/.ssh/*` files, curl or wget that sends data, `scp`, rsync to or from a remote, npm/pip/brew installs, and `git push` to main or master. Rules are plain code with globs, not another AI. The file explains the format.

To change them, write `~/.nod/rules.yaml`. A rule there with the same name as a default replaces it, and `off: true` turns it off:
```yaml
allow:
  - name: git-push-main        # I push to main on purpose in my own repos
    bash: ["git push *"]
ask:
  - name: package-install
    off: true
```
```
nod rules list                                    # the active rules and where they came from
nod rules check '{"tool_name": "Bash", "tool_input": {"command": "git push origin main"}, "cwd": "."}'
```
Checking shell text is a best effort, not a sandbox. A plain `git push` while you're on main doesn't name the branch, so this rule misses it (the git pre-push hook still asks), and a command built at run time can do things its text doesn't show.

### The signed log
Every line in `~/.nod/log/` is signed with an Ed25519 key that Nod makes the first time it logs something (`~/.nod/keys`, private key mode 600). For now it's a software key on your computer; later the key's secure chip signs instead, with the same format.
```
nod log verify                  # the whole log: hash chain, every signature, and nothing cut off the end
nod log verify 2026-12-05       # one day
nod log sessions                # session IDs
nod log export --session a1b2 --format md     # or csv, or pdf (--out FILE)
```
`verify` names the first broken line. `export` shows who approved what and when, the instrument settings and image numbers for airlock sessions, and ends with the result of verifying the whole log. A software key shows that the log wasn't changed after it was written. It can't show that nobody with access to your computer made a forgery, since they could use the key too.

### git push
```
nod install-git /path/to/repo           # or set core.hooksPath for every repo
```
Each push waits on the git lane with branch, commit count and +/- lines. Force pushes and branch deletes need the hold. If the key is unavailable, the push goes through and prints a note. Set `NOD_GIT_STRICT=1` to block instead.

### Other chat apps (MCP clients)
For the Claude desktop app, use the Bluetooth route in section 5; it is enforced by the app. For other chat apps that support MCP servers, the bridge below is cooperative: chat apps don't have a hook that sees every action. The `nod` MCP server gives the model three tools: `request_approval`, `check_approval` and `notify_done`. Its instructions tell the model to call `request_approval` before anything with side effects and to stop on DENIED. It works because the model follows those instructions, not because the app enforces them. Keep the app's own confirmations for anything that really matters.

Example config (Claude Desktop format, `claude_desktop_config.json`; other apps use a similar block):
```json
{ "mcpServers": { "nod": { "command": "nod", "args": ["mcp"], "env": { "NOD_SOURCE": "chat" } } } }
```
Set the nod tools to "always allow" in the app so the key is the only place you answer. Long waits are split into 45 s calls (PENDING then `check_approval`), because chat apps time out long tool calls. A web-only chat (claude.ai in a browser) can't reach a server on your laptop without exposing it to the internet, so v1 doesn't support it.

### Nod Dot (Mac and Windows)
A tiny dot in a corner of your screen that you mostly won't notice. It turns amber when a request is waiting and red when one is risky. Hold your key and the dot pulses twice and opens into a panel, about a fifth of the screen, with the whole request: the full command or diff, the folder, why it was flagged, and Claude's own one-line reason (labelled as Claude's). Tap the key to approve, double-tap to reject. The panel can't approve anything itself; only the key can. Clicks pass straight through the dot while it's closed.

```
cd desktop && npm install && npm start     # run it
npm run dist:mac                            # build a .dmg (on a Mac)
npm run dist:win                            # build a Windows installer (on Windows)
```
Pick the corner and turn on "Open at login" from its menu-bar (Mac) or tray (Windows) icon. Details in `desktop/README.md`. The same menu shows how many agent units (`nod agent`, see `airlock/README.md`) are used this month, and agent and airlock requests show it in the panel.

### Anything else
`nod ask --source codex --l1 "Shell" --l2 "pytest -q"` exits 0 on approve, 1 on deny, 2 if unavailable. `nod notify --l1 Done --l2 "export finished"` shows a note. Point any tool that has a pre-action hook at these.

## 7. Test without hardware

Four test suites, 112 checks, all passing:

```
cd firmware/sim && ./build.sh && python3 firmware_test.py   # 49: the real firmware, both protocols, gestures, hold to look, screenshots in shots/
cd host && python3 tests/e2e_test.py                        # 23: hooks, git, chat bridge against simulated keys
cd host && python3 tests/chain_test.py                      # 26: daemon -> firmware simulator over a fake Bluetooth link, incl. 10 requests at once
cd host && python3 tests/dot_test.py                        # 17: Nod Dot events, hold to look, matching codes, the panel can't approve, change notes
```

`firmware/sim` compiles `nod_key.cpp` unchanged for your computer, with stand-ins for the board, radio and screen and the real graphics and JSON libraries. Each TCP client is one Bluetooth connection, sent in 20-byte packets like a real default link, and every screen state is saved as a PNG. `host/tests/fakeble` swaps in for the `bleak` Bluetooth library so the real daemon talks to the simulator.

What these tests can't cover: the radio itself, pairing on a real OS, the screen's wiring, and a live Claude Code session. The Claude Code CLI couldn't sign in from the machine these were run on, so do one real run once you're set up: run `nod daemon --sim 1`, add the hooks block, ask Claude to run a command, then `nod press 0 tap`.

## 8. Safety rules built in
- Tile text is built from the real command, path or URL, never from the model's description of it.
- Risky patterns (rm -rf, sudo, force push, curl piped to a shell, chmod 777, dd, publish, DROP TABLE, terraform destroy, and in chats delete, buy, pay, transfer) are marked red on the key and the dot. They take the same tap, double-tap and hold as everything else, so the red is your cue to hold and read it first.
- The Nod Dot panel only shows requests. It has no way to approve one: answers come from the key. Its Change box can attach "do this instead" to the request it is showing, and that note only reaches the agent when you double tap the key to reject. The key and the panel show the same code so a swapped request is easy to spot.
- A timeout or a dead link never approves.
- The daemon listens only on 127.0.0.1 and wants a random token from `~/.nod/token`, so a web page can't send approvals to it.
- If a hook process is killed (you answered in the terminal instead), its tile comes off the key.
