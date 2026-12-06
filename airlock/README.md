# Nod airlock (exploring)

Early work on Nod Science: letting an AI agent help set up lab instrument software that runs on old,
offline computers, with rules written in code, a tap on the key at the bench before anything important
runs, and a full log. This is a direction we're testing, not a decision, and it may change.

Nothing here talks to real instruments yet.

## Fake ImageLab

`sim/fake_imagelab.py` is a pure-Python fake of an old gel-imager program, "ImageLab 4.2 (simulated)".
It draws 1280x800 frames and takes `click(x, y)`, `type(text)` and `key(combo)` like a real screen.
`profiles/imagelab_sim.yaml` says where every field, button, menu and dialog sits; read it with
`airlock.profile.load("imagelab_sim")`.

## Snapshots

`snapshot.py` turns one screen frame plus a profile into the snapshot message in `spec/formats.md`:
the window title, each visible field read with OCR, the visible buttons and dialogs, and numbers for
the image panel (saturated fraction, mean brightness, sharpness). A region OCR can't read with
confidence is listed in `unreadable`, never guessed. Drivers (`drivers/`) give it frames: `SimDriver`
wraps the fake ImageLab, and a hardware driver (HDMI capture, USB keyboard and mouse) comes later.

```
nod airlock snapshot --sim          # needs the airlock package and Tesseract (brew install tesseract)
```

## The airlock

`service.py` takes one command at a time (the command message in `spec/formats.md`: set, click, key,
wait_for or request_screenshot; anything else is refused) and:

1. checks it against the instrument rules in `rules/imagelab_sim.yaml` (format in `rules.py`):
   block, then value ranges, then ask, then allow, then "otherwise";
2. if a rule asks, sends an approval request through the Nod daemon, so it shows on the key and in
   Nod Dot like any other request. Only a tap runs it. A double tap, no answer in time, or no daemon
   means it doesn't run;
3. runs it through the driver (set = click the field, select all, type, Enter);
4. takes a new snapshot and checks that the change really happened. The result says `ok` and
   `verified`, with a reason when either is false.

`request_screenshot` always needs a tap, and the picture is cut to the instrument window. Every
command, answer and result goes into the Nod event log (`~/.nod/log/`) with source "airlock".

Blocked in the sample rules: anything in Settings > Calibration (including every command while it is
open), any window that isn't the instrument, and key combos that delete or quit. Exposure is limited
to 0.1 to 5 s. Acquire, Save, Export and screenshots ask. Setting Exposure or Filter, Preview, backing
out of a dialog and waiting are allowed. Anything else asks.

Try it by hand:
```
nod daemon --sim 1                  # one terminal: a simulated key
nod airlock run --sim --view        # another: type commands, watch the instrument
nod press 0                         # a third: tap the key (nod press 0 double denies)
```
```
airlock> set exp 1.4
-> {"type": "command", "v": 1, "do": "set", "target": "Exposure (s)", "value": "1.4"}
<- {"type": "result", "v": 1, "ok": true, "verified": true, "reason": null}
airlock> click Acquire
   click Acquire: waiting for a tap on the Nod key (rule 'acquire'). Tap approves, double tap denies.
```

## Recipes

A recipe (`recipes/*.yaml` at the top of the repo) is a setup written down as plain steps: the airlock
commands, plus `adjust`, which changes one field within bounds until checks on the snapshot pass. The
format is explained in `recipe.py`; `recipes/gel_uv_sim.yaml` is an example: UV Trans filter, exposure
adjusted until the bands are bright but not saturated, Acquire, Save.

```
nod airlock record --sim my_setup              # type commands; the ones that run are saved to recipes/my_setup.yaml
nod airlock replay recipes/my_setup.yaml --sim # run it again, step by step
```

A replay goes through the airlock like a person typing: the rules apply, and Acquire, Save and OK wait
for a tap every time. A recipe has no way to turn a tap off. It stops at the first step that fails or
can't be confirmed, says which step and why, and runs nothing after it.

`adjust` searches by halving: too bright means lower, too dark means higher. It stops the recipe when
a bound is reached and the image still needs to go past it, when the checks pull opposite ways (some
pixels saturated while the image is too dark overall), or when it runs out of tries.

## The agent

`nod agent run --sim "TASK"` does a task through the airlock on its own. The code is in
`host/nod/agent/`.

```
nod agent run --sim "take a good UV image of the gel, nothing saturated"
nod agent run --sim "take a good UV image of the gel, nothing saturated" --no-recipe   # make the models do it
nod agent usage                                                                        # this month's units
```

Before every step it takes a snapshot and checks the task's checks. When all of them pass, it stops.
The checks come from the task's words (`tasks/imagelab_sim.yaml`: "uv" means Filter is UV Trans,
"nothing saturated" means saturated below 0.0001, and so on), or from `--check` options.

Then it picks a tier:
- **Recipe (0 units).** If a recipe's `match` words are all in the task, the recipe runs with no
  model. `recipes/gel_uv_sim.yaml` matches `[uv, gel]`.
- **Small model (1 unit a step).** Otherwise the small model (Claude Haiku 5.5) picks the next command.
- **Large model (20 units a step).** Claude Sonnet 5.5 takes the step when the small model says it's
  unsure, when the same command has failed twice, or when the screen doesn't match the profile (another
  window on top, a field that can't be read). If the large model is unsure too, the run stops and asks you.

A model gets only the text snapshot and the airlock commands (set, click, key, wait_for) as tools,
plus a way to say it's unsure. It never gets a screenshot. Every command goes to the airlock service, so
the rules and the taps apply exactly as they do to a person typing. If you decline a tap, the run stops.
The agent doesn't look for another way round.

Model names, effort, units, the monthly allowance and the step limit are in `host/nod/agent/agent.toml`.
To change one, put just that part in `~/.nod/agent.toml`. Usage is kept in `~/.nod/usage.json`. When a
step would go past the month's allowance, the agent pauses and asks on the Nod key: a tap allows 100
more units this month, a double tap stops the run. Nod Dot shows the month's units in its menu and on
agent and airlock requests.

The agent uses Claude only if `ANTHROPIC_API_KEY` is set (`pip install anthropic`, or
`pip install -e 'host[agent]'`). Nod reads the key from that variable and nowhere else, and never
prints, logs or saves it. Without the variable, a FakeModel plays back the scripted answers in
`host/nod/agent/fake_answers.json`, so everything runs with no key. Its steps still count units, so
you can try the allowance.

## Setup

```
brew install tesseract                                                    # OCR
python3 -m venv airlock/.venv && airlock/.venv/bin/pip install -e airlock   # Pillow, PyYAML, numpy, pytesseract
host/.venv/bin/pip install -e airlock                                      # so the nod command has the airlock too
airlock/.venv/bin/python -m airlock.sim.view                               # use it by hand
airlock/.venv/bin/python airlock/tests/imagelab_sim_test.py                # tests
airlock/.venv/bin/python airlock/tests/snapshot_test.py                   # needs Tesseract
airlock/.venv/bin/python airlock/tests/airlock_test.py                    # needs Tesseract; starts a sim daemon
airlock/.venv/bin/python airlock/tests/recipe_test.py                     # needs Tesseract; starts a sim daemon
PYTHONPATH=host airlock/.venv/bin/python host/tests/agent_test.py         # the agent; no key, no Tesseract needed
```

Brightness grows with exposure x gain. With the default UV Trans filter at gain 1.0, the brightest band
saturates (shows red) a little above 2.0 s. Acquired, saved and exported files go to a folder in your
temp dir unless you pass `--out DIR` to the viewer or `FakeImageLab(out_dir)`.
