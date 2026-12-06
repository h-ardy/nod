"""Instrument rules: what the airlock may do on its own, what needs a tap, and what it never does.

A rules file (airlock/rules/<name>.yaml) has:

    instrument: Gel imager (ImageLab, simulated)    shown on the key and in Nod Dot
    profile:    imagelab_sim                        the screen profile it goes with
    window:     ImageLab 4.2 (simulated)            the instrument's window title
    otherwise:  ask                                 what happens to a command no rule names (ask or block)
    ranges:                                         allowed values for fields (inclusive)
      Exposure (s): [0.1, 5]
    block: [rule, ...]
    ask:   [rule, ...]
    allow: [rule, ...]

A rule has a name (it goes in the event log) and one or more conditions, all of which must match:

    do:            set | click | key | wait_for | request_screenshot, or a list of them
    target:        a field, button or menu name from the profile, or a list
    value:         for key, the key combo, or a list (matched without regard to case)
    area:          a screen from the profile, e.g. calibration. Matches any command while that screen
                   is open, and any command on a control in it or on a control that opens it.
    other_windows: true. Matches any command while the screen shows a window other than the instrument
                   (or its title can't be read, so it can't be shown to be the instrument).

Order: block rules, then ranges, then ask, then allow, then "otherwise". So a command that matches both
an ask and an allow rule asks. A set on a field with a range is blocked if the value isn't a plain
number inside it, whatever the other lists say.
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .protocol import COMMANDS

RULES_DIR = Path(__file__).resolve().parent / "rules"
NUMBER = re.compile(r"^-?(\d+\.?\d*|\.\d+)$")
CONDITIONS = ("do", "target", "value", "area", "other_windows")
KEY_ALIASES = {"return": "enter", "esc": "escape", "control": "ctrl", "command": "cmd", "option": "alt"}


class RulesError(ValueError):
    pass


def norm_key(combo):
    parts = [p.strip().lower() for p in str(combo).replace(" ", "").split("+")]
    return "+".join(KEY_ALIASES.get(p, p) for p in parts)


@dataclass
class Rule:
    name: str
    action: str
    do: tuple = ()
    target: tuple = ()
    value: tuple = ()
    area: str = None
    other_windows: bool = False

    def describe(self):
        bits = []
        if self.do:
            bits.append("do " + " or ".join(self.do))
        if self.target:
            bits.append("target " + " or ".join(self.target))
        if self.value:
            bits.append("value " + " or ".join(self.value))
        if self.area:
            bits.append(f"anything in the {self.area} screen")
        if self.other_windows:
            bits.append("any window that isn't the instrument")
        return ", ".join(bits)


@dataclass
class Decision:
    action: str          # allow | ask | block
    rule: str            # rule name, "range <field>", or "otherwise"
    why: str = ""


@dataclass
class Rules:
    instrument: str
    profile: str
    window: str
    otherwise: str
    ranges: dict = field(default_factory=dict)
    lists: dict = field(default_factory=dict)      # action -> [Rule]
    path: str = ""

    def all(self):
        return [r for a in ("block", "ask", "allow") for r in self.lists.get(a, [])]


def _texts(where, v):
    vs = v if isinstance(v, list) else [v]
    for x in vs:
        if not isinstance(x, (str, int, float)) or isinstance(x, bool):
            raise RulesError(f"{where}: {x!r} isn't text. Put quotes around it (YAML reads Yes and No as true and false)")
    return tuple(str(x) for x in vs)


def load(name="imagelab_sim", path=None) -> Rules:
    p = Path(path) if path else RULES_DIR / f"{name}.yaml"
    try:
        doc = yaml.safe_load(p.read_text())
    except (OSError, yaml.YAMLError) as e:
        raise RulesError(f"can't read {p}: {e}") from None
    if not isinstance(doc, dict):
        raise RulesError(f"{p.name}: expected a mapping at the top")
    for k in ("instrument", "profile", "window"):
        if not isinstance(doc.get(k), str) or not doc[k].strip():
            raise RulesError(f"{p.name}: '{k}' is missing")
    otherwise = doc.get("otherwise", "ask")
    if otherwise not in ("ask", "block"):
        raise RulesError(f"{p.name}: otherwise must be ask or block, not {otherwise!r}")
    ranges = {}
    for fname, rng in (doc.get("ranges") or {}).items():
        if (not isinstance(rng, list) or len(rng) != 2 or not all(isinstance(x, (int, float)) and not isinstance(x, bool)
                                                                   for x in rng) or rng[0] > rng[1]):
            raise RulesError(f"{p.name}: range for {fname} must be [low, high]")
        ranges[str(fname)] = (float(rng[0]), float(rng[1]))
    lists, names = {}, set()
    for action in ("block", "ask", "allow"):
        lists[action] = []
        for i, item in enumerate(doc.get(action) or []):
            where = f"{p.name}: {action} #{i + 1}"
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                raise RulesError(f"{where} needs a name")
            where = f"{p.name}: {action} '{item['name']}'"
            extra = set(item) - {"name", *CONDITIONS}
            if extra:
                raise RulesError(f"{where} has unknown key{'s' if len(extra) > 1 else ''} {', '.join(sorted(extra))}")
            if not any(k in item for k in CONDITIONS):
                raise RulesError(f"{where} has no conditions, so it would match everything")
            if item["name"] in names:
                raise RulesError(f"{where}: the name is used twice")
            names.add(item["name"])
            r = Rule(item["name"], action)
            if "do" in item:
                r.do = _texts(where, item["do"])
                bad = [d for d in r.do if d not in COMMANDS]
                if bad:
                    raise RulesError(f"{where}: unknown command {bad[0]}")
            if "target" in item:
                r.target = _texts(where, item["target"])
            if "value" in item:
                r.value = tuple(norm_key(v) for v in _texts(where, item["value"]))
            if "area" in item:
                r.area = _texts(where, item["area"])[0]
            if "other_windows" in item:
                if item["other_windows"] is not True:
                    raise RulesError(f"{where}: other_windows can only be true")
                r.other_windows = True
            lists[action].append(r)
    return Rules(doc["instrument"], doc["profile"], doc["window"], otherwise, ranges, lists, str(p))


def check_profile(rules, prof):
    """Every target, area and range in the rules must exist in the profile. Returns a list of problems."""
    labels = {r.info.get("label", r.name) for regions in prof.regions.values() for r in regions.values()}
    out = [f"range for unknown field {f}" for f in rules.ranges if f not in labels]
    for r in rules.all():
        out += [f"rule {r.name}: unknown target {t}" for t in r.target if t not in labels]
        if r.area and r.area not in prof.regions:
            out.append(f"rule {r.name}: unknown area {r.area}")
    return out


# ------------------------------------------------------------------ matching
def area_open(prof, screen, snap):
    """Is this profile screen showing, going by the snapshot?"""
    regions = prof.regions.get(screen, {})
    dlg = next((r for r in regions.values() if r.kind == "dialog"), None)
    if dlg:
        return dlg.info.get("label", dlg.name) in snap.get("dialogs", [])
    items = {r.info.get("label", r.name) for r in regions.values() if r.kind == "button"}
    return bool(items & set(snap.get("buttons", [])))


def _in_area(prof, screen, target):
    if target is None:
        return False
    for regions in prof.regions.values():
        for r in regions.values():
            if r.info.get("label", r.name) == target and (r.screen == screen or r.info.get("opens") == screen):
                return True
    return False


def screen_name(prof, screen):
    """A screen as a person would call it: the dialog's title, or "the Filter list", "the Settings menu"."""
    regions = prof.regions.get(screen, {})
    dlg = next((r for r in regions.values() if r.kind == "dialog"), None)
    if dlg:
        return f"the {dlg.info.get('label', dlg.name)} dialog"
    for regs in prof.regions.values():
        for r in regs.values():
            if r.info.get("opens") == screen:
                return f"the {r.info.get('label', r.name)} {'list' if r.kind == 'dropdown' else 'menu'}"
    return f"the {screen.replace('_', ' ')} screen"


def window_ok(rules, snap):
    return " ".join((snap.get("window") or "").split()) == " ".join(rules.window.split())


def matches(rule, cmd, snap, prof, rules):
    if rule.do and cmd["do"] not in rule.do:
        return False
    if rule.target and cmd.get("target") not in rule.target:
        return False
    if rule.value and (cmd["do"] != "key" or norm_key(cmd.get("value")) not in rule.value):
        return False
    if rule.area and not (area_open(prof, rule.area, snap) or _in_area(prof, rule.area, cmd.get("target"))):
        return False
    if rule.other_windows and window_ok(rules, snap):
        return False
    return True


def check(rules, cmd, snap, prof) -> Decision:
    """cmd: a parsed command (protocol.parse). snap: the snapshot of the screen right now."""
    for r in rules.lists["block"]:
        if matches(r, cmd, snap, prof, rules):
            why = r.describe()
            if r.other_windows:
                why = f"the screen shows {snap.get('window')!r}, not {rules.window!r}" if snap.get("window") \
                    else "the window title can't be read, so it can't be shown to be the instrument"
            elif r.area and area_open(prof, r.area, snap):
                why = f"{screen_name(prof, r.area)} is open"
            elif r.area:
                why = f"{cmd['target']} is part of {screen_name(prof, r.area)}, or opens it"
            elif r.value:
                why = f"the key {cmd['value']} isn't allowed"
            return Decision("block", r.name, why)
    if cmd["do"] == "set" and cmd["target"] in rules.ranges:
        lo, hi = rules.ranges[cmd["target"]]
        v = cmd["value"].strip()
        if not NUMBER.match(v) or not lo <= float(v) <= hi:
            return Decision("block", f"range {cmd['target']}", f"{cmd['target']} must be a number from {lo:g} to {hi:g}")
    for action in ("ask", "allow"):
        for r in rules.lists[action]:
            if matches(r, cmd, snap, prof, rules):
                return Decision(action, r.name, r.describe())
    return Decision(rules.otherwise, "otherwise", "no rule names this command")
