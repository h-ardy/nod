"""nod agent run --sim "TASK" and nod agent usage."""
import glob
import os
import sys
from pathlib import Path

from .. import client, config, eventlog
from . import checks as checks_mod, models as models_mod, settings as settings_mod, usage as usage_mod

REPO = Path(__file__).resolve().parents[3]


def _airlock():
    """The airlock package: installed, or from the repo next to host/."""
    try:
        import airlock  # noqa: F401
    except ImportError:
        sys.path.insert(0, str(REPO))
    from airlock import console, profile, recipe, rules, snapshot
    from airlock.drivers import SimDriver
    from airlock.service import Service
    return console, profile, recipe, rules, snapshot, SimDriver, Service


def menu_for(prof, rules):
    """Field and button names from the profile, for the model's tools."""
    label = lambda r: r.info.get("label", r.name)  # noqa: E731
    regions = [r for regs in prof.regions.values() for r in regs.values()]
    fields, seen = [], set()
    for r in regions:
        if r.kind in ("field", "dropdown") and label(r) not in seen:
            seen.add(label(r))
            fields.append((label(r), r.info.get("options") if r.kind == "dropdown" else None, rules.ranges.get(label(r))))
    buttons = sorted({label(r) for r in regions if r.kind in ("button", "menu", "checkbox")})
    return {"fields": fields, "buttons": buttons}


def task_checks(task, given, prof_name, airlock_dir):
    """--check options if any, else the instrument's task words. [] if nothing applies."""
    if given:
        return [checks_mod.parse(c) for c in given]
    import yaml
    path = Path(airlock_dir) / "tasks" / f"{prof_name}.yaml"
    if not path.exists():
        return []
    doc = yaml.safe_load(path.read_text()) or {}
    return checks_mod.from_phrases(task, doc.get("phrases"), path.name)


def find_recipe(task, recipe_mod, prof, rules, rules_name, folder):
    """The first recipe (by file name) whose match words are all in the task and that fits this
    instrument, or None. Recipes that don't load are skipped with a note."""
    notes = []
    tw = checks_mod.words(task)
    for path in sorted(glob.glob(os.path.join(folder, "*.yaml"))):
        try:
            r = recipe_mod.load(path, prof, rules)
        except Exception as e:  # noqa: BLE001
            notes.append(f"skipped {os.path.basename(path)}: {e}")
            continue
        if r.match and r.rules == rules_name and r.profile == rules.profile and checks_mod.has_words(tw, r.match):
            return r, notes
    return None, notes


def ask_on_key(cfg, say):
    """ask_more for the loop: asks on the Nod key; a tap allows cfg extend_by more units this month."""
    more = cfg["usage"]["extend_by"]

    def ask(d, need):
        total = d["allowance"] + d["extra"]
        detail = "\n".join([
            "The agent has used this month's allowance and is paused.",
            f"Used: {d['used']:g} of {total:g} units in {d['month']}.",
            f"Its next step costs {need:g}.",
            f"Tap: allow {more:g} more units this month and carry on.",
            "Double tap: stop the run here.",
            "",
            f"The allowance is in {settings_mod.user_path()} ([usage] monthly_units).",
        ])
        say(f"   Asking on the Nod key: tap allows {more:g} more units, double tap stops.")
        try:
            res = client.ask("agent", "UNITS USED UP", f"{d['used']:g} OF {total:g} THIS MONTH", f"TAP: +{more:g}",
                             False, wait=config.load()["ask_ttl"] + 2, detail=detail,
                             why="The agent's monthly allowance ran out. It won't continue unless you allow more.")
        except Exception:  # noqa: BLE001
            res = {"decision": "unavailable"}
        d = res.get("decision")
        if d == "allow":
            return more
        say("   " + {"deny": "You said no.", "timeout": "No answer in time."}.get(
            d, "The Nod key couldn't be asked (is the daemon running?)."))
        return 0
    return ask


def run(args):
    if not args.sim:
        print("Only --sim works so far: the agent drives the fake ImageLab through the airlock.", file=sys.stderr)
        return 2
    try:
        console, profile_mod, recipe_mod, rules_mod, snapshot_mod, SimDriver, Service = _airlock()
    except ImportError as e:
        print(f"nod agent needs the airlock package and its dependencies ({e}).\nFrom the repo: pip install -e airlock",
              file=sys.stderr)
        return 1
    import airlock

    def say(*a):
        print(*a, flush=True)
    try:
        cfg = settings_mod.load({"loop": {"max_steps": args.max_steps}} if args.max_steps else None)
        snapshot_mod._tess()
        rules_name = "imagelab_sim"
        rules = rules_mod.load(rules_name)
        prof = profile_mod.load(rules.profile)
        checks = task_checks(args.task, args.check, rules.profile, os.path.dirname(airlock.__file__))
        model, model_note = models_mod.choose()
    except (settings_mod.SettingsError, checks_mod.CheckError, models_mod.ModelError, rules_mod.RulesError) as e:
        print(e, file=sys.stderr)
        return 2
    except snapshot_mod.OcrUnavailable as e:
        print(e, file=sys.stderr)
        return 1
    if not checks:
        print("This task has no checks, so the agent couldn't tell when it's done. Add some, like\n"
              '  --check "saturated below 0.0001" --check "Filter is UV Trans" --check "shows acquired"\n'
              f"or add words for it to airlock/tasks/{rules.profile}.yaml.", file=sys.stderr)
        return 2

    recipe, notes = (None, []) if args.no_recipe else find_recipe(args.task, recipe_mod, prof, rules, rules_name,
                                                                   args.recipes or str(REPO / "recipes"))
    drv = SimDriver(out_dir=args.out)
    svc = Service(drv, prof, rules, on_ask=lambda text: say("   " + text + ". Tap approves, double tap denies."))
    usage = usage_mod.Usage(cfg["usage"]["monthly_units"])

    def log(**line):
        eventlog.write("agent", session=svc.session, **line)

    say(f"Task: {args.task}")
    say("Checks: " + "; ".join(c.text() + (f" ({c.source})" if c.source else "") for c in checks))
    say(f"Small model {cfg['models']['small']['id']} ({cfg['models']['small']['units']:g} unit a step), "
        f"large model {cfg['models']['large']['id']} ({cfg['models']['large']['units']:g} units a step), "
        f"at most {cfg['loop']['max_steps']} steps.")
    say(model_note)
    for n in notes:
        say(f"Recipes: {n}")
    if not args.no_recipe and not recipe:
        say("No recipe fits this task, so the models take every step.")
    say(f"Usage: {usage_mod.text(usage.read())} ({usage.file})")
    say(f"The fake instrument writes files to {drv.app.out_dir}")
    console._daemon_note(say)
    say(f"Session {svc.session} (nod log export --session {svc.session} --format md)")

    from .loop import Agent
    agent = Agent(svc, model, cfg, usage, checks, menu=menu_for(prof, rules), recipe=recipe, replay=recipe_mod.replay,
                  say=say, ask_more=ask_on_key(cfg, say), log=log)

    def work():
        try:
            res = agent.run(args.task)
        except snapshot_mod.OcrUnavailable as e:
            say(str(e))
            return 1
        spent = ", ".join(f"{t} {u:g}" for t, u in res.units.items() if u) or "none"
        say(f"Units this run: {spent}. {usage_mod.text(usage.read())}.")
        return 0 if res.status == "done" else 1
    return console._with_view(args.view, drv, 0.75, work)


def show_usage(args):
    try:
        cfg = settings_mod.load()
    except settings_mod.SettingsError as e:
        print(e, file=sys.stderr)
        return 2
    u = usage_mod.Usage(cfg["usage"]["monthly_units"])
    d = u.read()
    print(usage_mod.text(d))
    print("  by tier: " + ", ".join(f"{t} {d['units'][t]:g} units in {d['steps'][t]:g} steps" for t in usage_mod.TIERS))
    print(f"  file: {u.file}")
    return 0


def main(args):
    if args.action == "usage":
        return show_usage(args)
    if not args.task:
        print('nod agent run needs a task, like: nod agent run --sim "take a good UV image of the gel"', file=sys.stderr)
        return 2
    return run(args)
