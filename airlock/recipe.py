"""Recipes: a setup written down as plain steps, replayed through the airlock (service.py).

A recipe is a YAML file (recipes/<name>.yaml):

    name: gel_uv_sim
    profile: imagelab_sim          # the screen profile
    rules: imagelab_sim            # the instrument rules every step is checked against
    match: [uv, gel]               # optional: nod agent run uses this recipe for a task with all these words
    steps:
      - set: Filter                # the five airlock commands
        value: UV Trans
      - click: Acquire
      - key: Escape
      - wait_for: Saved gel_uv.png
        timeout_s: 5
      - request_screenshot
      - adjust: Exposure (s)       # change one field within bounds until checks on the snapshot pass
        between: [0.1, 5]
        refresh: Preview           # button to click after each change, to get a new image
        until:
          saturated: {below: 0.005}
          mean: {between: [0.35, 0.65]}
        tries: 8

Every step goes through the airlock, so the instrument rules apply to a replay exactly as to a person
typing: blocked steps stop the recipe, and gated steps (Acquire, Save, ...) wait for a tap every time.
A recipe can't turn a tap off.

adjust checks the image numbers in the snapshot (saturated, mean, sharpness) with below, above or
between. It assumes they rise as the field rises (true for exposure and gain) and searches by halving:
too bright means the answer is lower, too dark means higher. The first time it has to go one way, it
tries that bound itself; after that it halves the gap. With a lower bound above 0 it halves on a log
scale (between 0.1 and 5 s it tries 0.71 s), since exposure works in ratios. It stops, and the recipe
with it, when the checks pull in opposite directions (saturated and too dark at once), when a bound is
reached and the image still needs to go past it, when no value is left to try, or after "tries" tries.

A replay stops at the first step that fails or can't be confirmed, and says which and why. Nothing
after it runs.

match is only read by the agent (nod agent run): a task like "take a good UV image of the gel" has
every word in [uv, gel], so the agent replays this recipe instead of asking a model. A recipe without
match is never picked by the agent. Recorded recipes have none until you add it.
"""
import hashlib
import math
import time
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import profile as profile_mod, protocol, rules as rules_mod
from .protocol import COMMANDS

VERBS = COMMANDS + ("adjust",)
METRICS = ("saturated", "mean", "sharpness")
ADJUST_KEYS = {"adjust", "between", "refresh", "until", "tries", "start"}
MAX_TRIES = 30


class RecipeError(ValueError):
    pass


@dataclass
class Check:
    metric: str
    lo: float = None
    hi: float = None

    def text(self):
        if self.lo is not None and self.hi is not None:
            return f"{self.metric} {self.lo:g} to {self.hi:g}"
        return f"{self.metric} below {self.hi:g}" if self.hi is not None else f"{self.metric} above {self.lo:g}"

    def need(self, numbers):
        """+1 if the image needs this number higher, -1 if lower, 0 if it's fine. Bounds are exclusive
        for below and above, inclusive for between."""
        v = numbers[self.metric]
        if self.lo is not None and (v < self.lo or (v == self.lo and self.hi is None)):
            return 1
        if self.hi is not None and (v > self.hi or (v == self.hi and self.lo is None)):
            return -1
        return 0


@dataclass
class Adjust:
    field: str
    lo: float
    hi: float
    checks: list
    tries: int = 8
    refresh: str = None
    start: float = None

    def text(self):
        return (f"adjust {self.field} from {self.lo:g} to {self.hi:g} until " + ", ".join(c.text() for c in self.checks)
                + f" (at most {self.tries} tries)")


@dataclass
class Recipe:
    name: str
    profile: str
    rules: str
    steps: list            # command dicts (protocol messages) or Adjust
    path: str = ""
    digest: str = ""
    extra: dict = field(default_factory=dict)
    match: list = field(default_factory=list)     # words a task must contain for the agent to use this recipe


def step_text(step):
    return step.text() if isinstance(step, Adjust) else protocol.describe(protocol.parse(step))


# ------------------------------------------------------------------ loading
def _num(where, v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise RecipeError(f"{where}: {v!r} isn't a number")
    return float(v)


def _text(where, v):
    if isinstance(v, bool) or v is None or isinstance(v, (dict, list)):
        raise RecipeError(f"{where}: {v!r} isn't text. Put quotes around it (YAML reads Yes and No as true and false)")
    return str(v)


def _adjust(where, item):
    extra = set(item) - ADJUST_KEYS
    if extra:
        raise RecipeError(f"{where}: unknown key{'s' if len(extra) > 1 else ''} {', '.join(sorted(extra))}")
    b = item.get("between")
    if not isinstance(b, list) or len(b) != 2:
        raise RecipeError(f"{where}: between must be [low, high]")
    lo, hi = _num(where, b[0]), _num(where, b[1])
    if lo >= hi:
        raise RecipeError(f"{where}: between needs low < high")
    until = item.get("until")
    if not isinstance(until, dict) or not until:
        raise RecipeError(f"{where}: until needs at least one check, e.g. saturated: {{below: 0.005}}")
    checks = []
    for metric, cond in until.items():
        if metric not in METRICS:
            raise RecipeError(f"{where}: can't check {metric!r}; the snapshot has {', '.join(METRICS)}")
        if not isinstance(cond, dict) or len(cond) != 1 or next(iter(cond)) not in ("below", "above", "between"):
            raise RecipeError(f"{where}: {metric} needs one of below: N, above: N or between: [low, high]")
        (op, v), = cond.items()
        if op == "between":
            if not isinstance(v, list) or len(v) != 2 or _num(where, v[0]) > _num(where, v[1]):
                raise RecipeError(f"{where}: {metric} between must be [low, high]")
            checks.append(Check(metric, float(v[0]), float(v[1])))
        else:
            checks.append(Check(metric, **({"hi": _num(where, v)} if op == "below" else {"lo": _num(where, v)})))
    tries = item.get("tries", 8)
    if isinstance(tries, bool) or not isinstance(tries, int) or not 1 <= tries <= MAX_TRIES:
        raise RecipeError(f"{where}: tries must be a whole number from 1 to {MAX_TRIES}")
    start = item.get("start")
    if start is not None:
        start = _num(where, start)
        if not lo <= start <= hi:
            raise RecipeError(f"{where}: start must be inside between")
    refresh = _text(where, item["refresh"]) if item.get("refresh") is not None else None
    return Adjust(_text(where, item["adjust"]), lo, hi, checks, tries, refresh, start)


def _command(where, item):
    if isinstance(item, str):
        if item != "request_screenshot":
            raise RecipeError(f"{where}: {item!r} isn't a step. Only request_screenshot can stand alone")
        return protocol.command("request_screenshot")
    verbs = [k for k in item if k in VERBS]
    if len(verbs) != 1:
        raise RecipeError(f"{where}: a step needs exactly one of {', '.join(VERBS)}")
    do = verbs[0]
    if do == "adjust":
        return _adjust(where, item)
    allowed = {do, "value"} if do == "set" else {do, "timeout_s"} if do == "wait_for" else {do}
    extra = set(item) - allowed
    if extra:
        raise RecipeError(f"{where}: '{do}' doesn't take {', '.join(sorted(extra))}")
    if do == "set":
        if "value" not in item:
            raise RecipeError(f"{where}: set needs a value")
        msg = protocol.command("set", _text(where, item["set"]), _text(where, item["value"]))
    elif do == "click":
        msg = protocol.command("click", _text(where, item["click"]))
    elif do in ("key", "wait_for"):
        msg = protocol.command(do, value=_text(where, item[do]),
                               timeout_s=item.get("timeout_s"))
    else:
        if item[do] not in (True, None):
            raise RecipeError(f"{where}: write request_screenshot on its own")
        msg = protocol.command("request_screenshot")
    try:
        protocol.parse(msg)                    # the same check the airlock makes, so mistakes show up now
    except protocol.Refused as e:
        raise RecipeError(f"{where}: {e}") from None
    return msg


def load(path, prof=None, rules=None) -> Recipe:
    """Read and check a recipe. prof and rules default to the ones the recipe names."""
    p = Path(path)
    try:
        raw = p.read_bytes()
        doc = yaml.safe_load(raw)
    except (OSError, yaml.YAMLError) as e:
        raise RecipeError(f"can't read {p}: {e}") from None
    if not isinstance(doc, dict):
        raise RecipeError(f"{p.name}: expected a mapping at the top")
    for k in ("name", "profile", "rules"):
        if not isinstance(doc.get(k), str) or not doc[k].strip():
            raise RecipeError(f"{p.name}: '{k}' is missing")
    extra = set(doc) - {"name", "profile", "rules", "steps", "match"}
    if extra:
        raise RecipeError(f"{p.name}: unknown key{'s' if len(extra) > 1 else ''} {', '.join(sorted(extra))}")
    items = doc.get("steps")
    if not isinstance(items, list) or not items:
        raise RecipeError(f"{p.name}: no steps")
    steps = []
    for i, item in enumerate(items, 1):
        where = f"{p.name} step {i}"
        if not isinstance(item, (dict, str)):
            raise RecipeError(f"{where}: not a step")
        steps.append(_command(where, item))
    match = doc.get("match", [])
    if not isinstance(match, list) or not all(isinstance(w, str) and w.strip() and " " not in w.strip() for w in match):
        raise RecipeError(f"{p.name}: 'match' is a list of single words, like [uv, gel]")
    r = Recipe(doc["name"], doc["profile"], doc["rules"], steps, str(p), hashlib.sha256(raw).hexdigest(),
               match=[w.strip().lower() for w in match])
    prof = prof or profile_mod.load(r.profile)
    rules = rules or rules_mod.load(r.rules)
    problems = fit(r, prof, rules)
    if problems:
        raise RecipeError(f"{p.name}: " + "; ".join(problems))
    return r


def fit(recipe, prof, rules):
    """Names the recipe uses must exist in the profile, and adjust bounds must sit inside the rules' range."""
    out = []
    if rules.profile != recipe.profile:
        out.append(f"the rules are for profile {rules.profile}, the recipe for {recipe.profile}")
    regions = [r for regs in prof.regions.values() for r in regs.values()]
    label = lambda r: r.info.get("label", r.name)  # noqa: E731
    fields = {label(r): r for r in regions if r.kind in ("field", "dropdown")}
    clickable = {label(r) for r in regions if r.kind in ("button", "menu", "checkbox")}
    for i, s in enumerate(recipe.steps, 1):
        if isinstance(s, Adjust):
            r = fields.get(s.field)
            if r is None or "range" not in r.info:
                out.append(f"step {i}: {s.field} isn't a number field in the profile")
                continue
            if s.refresh and s.refresh not in clickable:
                out.append(f"step {i}: no button called {s.refresh}")
            rng = rules.ranges.get(s.field)
            if rng and not (rng[0] <= s.lo and s.hi <= rng[1]):
                out.append(f"step {i}: {s.lo:g} to {s.hi:g} goes outside the rules' range for {s.field}, "
                           f"{rng[0]:g} to {rng[1]:g}")
        elif s["do"] == "set" and s["target"] not in fields:
            out.append(f"step {i}: no field called {s['target']}")
        elif s["do"] == "click" and s["target"] not in clickable:
            out.append(f"step {i}: no button or menu called {s['target']}")
    return out


# ------------------------------------------------------------------ writing (record)
def _y(v):
    """A value as YAML, quoted when it would otherwise read as something else (Yes, 1.4, null ...)."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return f"{v:g}"
    return yaml.safe_dump(v, default_flow_style=True, width=1000, allow_unicode=True).strip().removesuffix("\n...")


def dump(name, prof_name, rules_name, commands, comment=""):
    """YAML text for a recipe made of airlock commands (what nod airlock record saves)."""
    lines = [f"# {line}".rstrip() for line in comment.splitlines()] + [
        f"name: {_y(name)}", f"profile: {_y(prof_name)}", f"rules: {_y(rules_name)}", "steps:"]
    for c in commands:
        do = c["do"]
        if do == "set":
            lines += [f"  - set: {_y(c['target'])}", f"    value: {_y(c['value'])}"]
        elif do == "click":
            lines.append(f"  - click: {_y(c['target'])}")
        elif do == "key":
            lines.append(f"  - key: {_y(c['value'])}")
        elif do == "wait_for":
            lines.append(f"  - wait_for: {_y(c['value'])}")
            if c.get("timeout_s") is not None:
                lines.append(f"    timeout_s: {_y(c['timeout_s'])}")
        else:
            lines.append("  - request_screenshot")
    return "\n".join(lines) + "\n"


RECORD_NOTE = """Recorded with nod airlock record on {date}. Edit freely: it's a plain list of steps.
Every step runs through the airlock when you replay it, so the instrument rules still apply and steps
like Acquire and Save still wait for a tap.
To let the airlock find a setting instead of using a fixed value, replace a set step with adjust:
  - adjust: Exposure (s)
    between: [0.1, 5]
    refresh: Preview
    until:
      saturated: {{below: 0.0005}}
      mean: {{between: [0.09, 0.15]}}
    tries: 8
Replay: nod airlock replay {path} --sim
"""


# ------------------------------------------------------------------ the search
@dataclass
class Try:
    value: float
    numbers: dict
    need: int              # +1 higher, -1 lower, 0 met, None conflict
    why: str


def judge(checks, numbers):
    """(+1 | -1 | 0 | None, text). None: the checks pull in opposite directions."""
    needs = {c.text(): c.need(numbers) for c in checks}
    up = [t for t, n in needs.items() if n > 0]
    down = [t for t, n in needs.items() if n < 0]
    nums = ", ".join(f"{m} {numbers[m]:g}" for m in METRICS if m in numbers)
    if up and down:
        return None, f"{nums}: needs higher for {', '.join(up)} but lower for {', '.join(down)}"
    if up:
        return 1, f"{nums}: too low for {', '.join(up)}"
    if down:
        return -1, f"{nums}: too high for {', '.join(down)}"
    return 0, f"{nums}: all checks pass"


def search(adj, measure, current=None, decimals=3, say=print):
    """Find a value for adj.field. measure(value) sets it, refreshes the image, and returns the image
    numbers (or raises Stop). Returns (value, tries). Raises Stop when it can't be met."""
    lo, hi = adj.lo, adj.hi
    rnd = lambda x: round(min(max(x, adj.lo), adj.hi), decimals)  # noqa: E731

    def middle(a, b):
        return math.sqrt(a * b) if a > 0 else (a + b) / 2

    x = rnd(adj.start if adj.start is not None else current if current is not None and lo <= current <= hi
            else middle(lo, hi))
    tries, tried = [], set()
    while len(tries) < adj.tries:
        tried.add(x)
        numbers = measure(x)
        need, why = judge(adj.checks, numbers)
        tries.append(Try(x, numbers, need, why))
        say(f"    try {len(tries)}: {adj.field} {x:.{decimals}f}  {why}")
        if need == 0:
            return x, tries
        if need is None:
            raise Stop(f"no {adj.field} value can fix this. At {x:g}: {why}")
        if need > 0:
            if x >= adj.hi:
                raise Stop(f"{adj.field} is at its upper bound {adj.hi:g} and the image still needs to go higher ({why})")
            lo = x
            bound = adj.hi
        else:
            if x <= adj.lo:
                raise Stop(f"{adj.field} is at its lower bound {adj.lo:g} and the image still needs to go lower ({why})")
            hi = x
            bound = adj.lo
        # nothing has been seen on that side yet: try the bound itself, so bounds that can't work stop
        # the recipe at once with a clear reason. After that, halve.
        nxt = bound if (lo, hi)[need > 0] == bound and bound not in tried else rnd(middle(lo, hi))
        if nxt in tried:
            raise Stop(f"no {adj.field} value is left to try between {lo:g} and {hi:g} ({why})")
        x = nxt
    raise Stop(f"the checks weren't met in {adj.tries} tries (last: {adj.field} {tries[-1].value:g}, {tries[-1].why})")


class Stop(Exception):
    """The recipe can't go on. Its text says why, in plain words."""


# ------------------------------------------------------------------ replay
@dataclass
class Report:
    ok: bool
    done: int              # steps finished
    total: int
    message: str
    log: list = field(default_factory=list)       # (step number, text, result message or adjust value)
    images: list = field(default_factory=list)    # approved screenshots


def _fmt_decimals(region):
    f = str(region.info.get("format", ""))
    return len(f.split(".")[1]) if "." in f else 3


def replay(recipe, svc, say=print):
    """Run every step through the airlock service. Stops at the first step that fails."""
    n = len(recipe.steps)
    rep = Report(False, 0, n, "")
    say(f"Recipe {recipe.name} ({recipe.path}), {n} step{'s' if n != 1 else ''}, rules {recipe.rules}")
    svc.log("recipe", f"replay {recipe.name} started ({Path(recipe.path).name}, sha256 {recipe.digest[:12]})", "allow",
            tool="replay")
    for i, step in enumerate(recipe.steps, 1):
        say(f"{i}/{n} {step_text(step)}")
        try:
            if isinstance(step, Adjust):
                value = _adjust_step(step, svc, say)
                rep.log.append((i, step_text(step), value))
                say(f"    done: {step.field} {value:g}")
            else:
                out = svc.handle(step)
                rep.log.append((i, step_text(step), out.message))
                m = out.message
                if not m["ok"]:
                    raise Stop(m["reason"])
                if not m["verified"]:
                    raise Stop(f"it ran, but the result couldn't be confirmed: {m['reason']}")
                if out.image is not None:
                    rep.images.append(out.image)
                say("    ok")
        except Stop as e:
            seen = svc.last or {}
            where = f" Open on screen: {', '.join(seen['dialogs'])}." if seen.get("dialogs") else ""
            rep.message = (f"Stopped at step {i} of {n} ({step_text(step)}): {str(e).rstrip('.')}.{where} "
                           + ("Nothing after it ran." if i < n else ""))
            say(rep.message.strip())
            svc.log("recipe", f"replay {recipe.name} stopped at step {i}: {e}"[:200], "block", tool="replay")
            return rep
        rep.done = i
    rep.ok, rep.message = True, f"Done: all {n} steps ran and were confirmed."
    say(rep.message)
    svc.log("recipe", f"replay {recipe.name} finished, {n} steps", "allow", tool="replay")
    return rep


def _adjust_step(adj, svc, say):
    snap = svc.snap()
    region = svc.find(snap, adj.field, ("field",))
    decimals = _fmt_decimals(region) if region else 3
    try:
        current = float(snap["fields"].get(adj.field))
    except (TypeError, ValueError):
        current = None

    def measure(x):
        out = svc.handle(protocol.command("set", adj.field, f"{x:.{decimals}f}"))
        if not (out.message["ok"] and out.message["verified"]):
            raise Stop(f"setting {adj.field} to {x:g} didn't work: {out.message['reason']}")
        if adj.refresh:
            out = svc.handle(protocol.command("click", adj.refresh))
            # "nothing changed" is fine here: the same image again still has numbers to check
            if not out.message["ok"]:
                raise Stop(f"clicking {adj.refresh} didn't work: {out.message['reason']}")
        # the airlock's check after the last command read the screen; use that snapshot
        image = (svc.last or svc.snap()).get("image")
        if not image:
            raise Stop("there's no image on screen to check" + ("" if adj.refresh else " (does this step need refresh?)"))
        return image
    value, _ = search(adj, measure, current, decimals, say)
    return value
