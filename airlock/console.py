"""A prompt for typing airlock commands by hand: nod airlock run --sim [--view].
nod airlock record --sim NAME is the same prompt, and saves the commands that ran as recipes/NAME.yaml.
nod airlock replay recipes/NAME.yaml --sim runs a recipe (recipe.py) through the same airlock.

    set Exposure 1.4          set Filter White          click Acquire          key Escape
    wait_for Saved 5          screenshot                snapshot               help    quit

Or paste a whole command message: {"type": "command", "v": 1, "do": "click", "target": "Preview"}

Names are matched to the profile without regard to case, and a unique start is enough ("exp" is
"Exposure (s)"). The console only builds the command message; the airlock checks it like any other.
Commands that need a tap wait for one on the key (start a daemon first: nod daemon --sim 1, then
nod press 0 taps it). Each line prints the command it sent and the result that came back.
"""
import json
import os
import re
import shlex
import sys
import threading
import time

from . import profile as profile_mod, protocol, recipe as recipe_mod, rules as rules_mod, snapshot as snapshot_mod
from .drivers import SimDriver
from .service import Service, _nod

HELP = __doc__.split("\n\n")[1] + "\n\n" + __doc__.split("\n\n")[2]


def resolve(name, names):
    """Exact, then any case, then a unique start. Unknown names pass through for the airlock to refuse."""
    if name in names:
        return name
    low = [n for n in names if n.lower() == name.lower()]
    if len(low) == 1:
        return low[0]
    start = [n for n in names if n.lower().startswith(name.lower())]
    return start[0] if len(start) == 1 else name


def parse_line(line, prof):
    """One typed line -> a command message (dict), or a word for the console ("help", "quit", "snapshot")."""
    line = line.strip()
    if line.startswith("{"):
        return json.loads(line)
    try:
        words = shlex.split(line)
    except ValueError:
        words = line.split()
    if not words:
        return None
    do, rest = words[0].lower(), words[1:]
    labels = lambda kinds: sorted({r.info.get("label", r.name) for regs in prof.regions.values()  # noqa: E731
                                   for r in regs.values() if r.kind in kinds})
    if do in ("help", "?", "quit", "exit", "snapshot"):
        return do
    if do == "screenshot":
        do = "request_screenshot"
    if do == "set":
        fields = labels(("field", "dropdown"))
        for i in range(len(rest) - 1, 0, -1):            # "set Filter UV Trans": try the longest field name first
            name = resolve(" ".join(rest[:i]), fields)
            if name in fields:
                return protocol.command("set", name, " ".join(rest[i:]))
        return protocol.command("set", " ".join(rest[:-1]) or None, rest[-1] if rest else None)
    if do == "click":
        return protocol.command("click", resolve(" ".join(rest), labels(("button", "menu", "checkbox"))) or None)
    if do == "key":
        return protocol.command("key", value=" ".join(rest) or None)
    if do == "wait_for":
        if len(rest) > 1:
            try:
                return protocol.command("wait_for", value=" ".join(rest[:-1]), timeout_s=float(rest[-1]))
            except ValueError:
                pass
        return protocol.command("wait_for", value=" ".join(rest) or None)
    if do == "request_screenshot":
        return protocol.command("request_screenshot")
    # anything else goes through as typed, so you can see the airlock refuse it
    msg = protocol.command(do)
    if rest:
        msg["target"] = " ".join(rest)
    return msg


NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def recipe_path(name, folder="recipes"):
    if not NAME.match(name or ""):
        raise ValueError(f"{name!r} can't be a recipe name: use letters, digits, - and _")
    return os.path.join(folder, name + ".yaml")


def _with_view(view, drv, scale, work):
    """Run work() as is, or on a thread while the instrument's window owns the main thread."""
    if not view:
        return work()
    from .sim import view as view_mod
    done, box = threading.Event(), {}

    def worker():
        try:
            box["out"] = work()
        finally:
            done.set()
    threading.Thread(target=worker, daemon=True).start()
    view_mod.show(drv.app, scale, lock=drv.lock, poll_ms=200, stop=done.is_set)   # Tk has to own the main thread
    done.wait()
    return box.get("out", 1)


def _daemon_note(say):
    client, _, _ = _nod()
    try:
        client.status()
        say("The Nod daemon is running: anything that needs a tap shows on the key and in Nod Dot.")
    except Exception:  # noqa: BLE001
        say("The Nod daemon isn't running, so anything that needs a tap will be refused. "
            "Start one in another terminal: nod daemon --sim 1   (then nod press 0 taps the key)")


def run(sim=True, out=None, view=False, scale=0.75, rules_name="imagelab_sim", stdin=None, stdout=None,
        record=None, force=False):
    """record: a recipe name. The commands that run are saved to recipes/<name>.yaml at the end."""
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout

    def say(*a):
        print(*a, file=stdout, flush=True)

    rec_path = None
    if record is not None:
        rec_path = recipe_path(record)
        if os.path.exists(rec_path) and not force:
            say(f"{rec_path} already exists. Pick another name, or add --force to replace it.")
            return 2

    snapshot_mod._tess()                         # no Tesseract: stop now, with the brew command
    rules = rules_mod.load(rules_name)
    prof = profile_mod.load(rules.profile)
    drv = SimDriver(out_dir=out)
    svc = Service(drv, prof, rules, on_ask=lambda text: say("   " + text + ". Tap approves, double tap denies."))
    client, config, _ = _nod()
    shots = config.HOME / "airlock" / "screenshots"

    say(f"Airlock for {rules.instrument}. Rules: {rules.path}")
    say(f"The fake instrument writes files to {drv.app.out_dir}")
    _daemon_note(say)
    say(f"Session {svc.session} (nod log export --session {svc.session} --format md)")
    if rec_path:
        say(f"Recording: every command that runs is saved to {rec_path} when you quit.")
    say("Type help for commands, quit to stop.")
    recorded = []

    def loop():
        while True:
            try:
                stdout.write("airlock> ")
                stdout.flush()
                line = stdin.readline()
            except KeyboardInterrupt:
                break
            if not line:
                break
            try:
                msg = parse_line(line, prof)
            except json.JSONDecodeError as e:
                say(f"   not JSON: {e.msg}")
                continue
            if msg is None:
                continue
            if msg in ("quit", "exit"):
                break
            if msg in ("help", "?"):
                say(HELP)
                continue
            if msg == "snapshot":
                try:
                    say(json.dumps(svc.snap()))
                except snapshot_mod.OcrUnavailable as e:
                    say(f"   {e}")
                continue
            say("-> " + json.dumps(msg))
            try:
                res = svc.handle(msg)
            except snapshot_mod.OcrUnavailable as e:
                say(f"   {e}")
                continue
            say("<- " + json.dumps(res.message))
            if rec_path:
                if res.message["ok"]:
                    recorded.append(msg)
                    say(f"   recorded as step {len(recorded)}" + ("" if res.message["verified"] else
                                                                   ", though it couldn't be confirmed"))
                else:
                    say("   not recorded: it didn't run")
            if res.image is not None:
                shots.mkdir(parents=True, exist_ok=True)
                path = shots / time.strftime("screenshot_%Y%m%d-%H%M%S.png")
                res.image.save(path)
                os.chmod(path, 0o600)
                say(f"   saved {path}")

    def session():
        loop()
        if not rec_path:
            return 0
        if not recorded:
            say("Nothing ran, so no recipe was saved.")
            return 0
        os.makedirs(os.path.dirname(rec_path) or ".", exist_ok=True)
        note = recipe_mod.RECORD_NOTE.format(date=time.strftime("%Y-%m-%d %H:%M"), path=rec_path)
        with open(rec_path, "w") as f:
            f.write(recipe_mod.dump(record, rules.profile, rules_name, recorded, note))
        say(f"Saved {len(recorded)} step{'s' if len(recorded) != 1 else ''} to {rec_path}")
        return 0
    return _with_view(view, drv, scale, session)


def replay(path, sim=True, out=None, view=False, scale=0.75, stdout=None):
    """nod airlock replay: run a recipe file. 0 if every step ran and was confirmed, 1 if it stopped, 2 if
    the recipe has a mistake."""
    stdout = stdout or sys.stdout

    def say(*a):
        print(*a, file=stdout, flush=True)

    snapshot_mod._tess()
    try:
        rec = recipe_mod.load(path)
    except (recipe_mod.RecipeError, rules_mod.RulesError) as e:
        say(f"Can't replay: {e}")
        return 2
    prof, rules = profile_mod.load(rec.profile), rules_mod.load(rec.rules)
    drv = SimDriver(out_dir=out)
    svc = Service(drv, prof, rules, on_ask=lambda text: say("    " + text + ". Tap approves, double tap denies."))
    say(f"The fake instrument writes files to {drv.app.out_dir}")
    _daemon_note(say)
    say(f"Session {svc.session} (nod log export --session {svc.session} --format md)")
    return _with_view(view, drv, scale, lambda: 0 if recipe_mod.replay(rec, svc, say).ok else 1)
