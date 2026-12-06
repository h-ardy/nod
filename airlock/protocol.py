"""The airlock messages from spec/formats.md: snapshot (key -> app), command (app -> key), result (key -> app).

Every message carries "v": 1. A command is checked here before anything else looks at it: the only
commands are set, click, key, wait_for and request_screenshot, and anything else is refused.

    {"type": "command", "v": 1, "do": "set", "target": "Exposure (s)", "value": "1.4"}
    {"type": "result", "v": 1, "ok": true, "verified": true, "reason": null}

The snapshot message is built by snapshot.py.
"""
import json

VERSION = 1
COMMANDS = ("set", "click", "key", "wait_for", "request_screenshot")
WAIT_DEFAULT_S = 10
WAIT_MAX_S = 120
TEXT_MAX = 200
NAMED_KEYS = {"enter", "return", "tab", "escape", "esc", "backspace", "delete", "up", "down", "left", "right",
              "home", "end", "pageup", "pagedown"} | {f"f{i}" for i in range(1, 13)}
MODIFIERS = {"ctrl", "control", "cmd", "command", "alt", "option", "shift"}


class Refused(ValueError):
    """A command that isn't valid. Its text is the reason sent back in the result."""


def result(ok, verified=False, reason=None):
    return {"type": "result", "v": VERSION, "ok": bool(ok), "verified": bool(verified), "reason": reason}


def command(do, target=None, value=None, timeout_s=None):
    """Build a command message (for the console and tests)."""
    msg = {"type": "command", "v": VERSION, "do": do}
    if target is not None:
        msg["target"] = target
    if value is not None:
        msg["value"] = value
    if timeout_s is not None:
        msg["timeout_s"] = timeout_s
    return msg


def _text(msg, key, need):
    v = msg.get(key)
    if v is None:
        if need:
            raise Refused(f"'{msg['do']}' needs a {key}")
        return None
    if not isinstance(v, str) or not v.strip():
        raise Refused(f"{key} must be non-empty text")
    if len(v) > TEXT_MAX or any(not c.isprintable() for c in v):
        raise Refused(f"{key} must be at most {TEXT_MAX} printable characters")
    return v


def _key_combo(v):
    """A named key, or a combo like ctrl+a. Plain characters are refused: typing text goes through set,
    so a field's range rule can't be stepped around one key at a time."""
    parts = [p.strip().lower() for p in v.split("+")]
    *mods, last = parts
    if any(m not in MODIFIERS for m in mods) or len(set(mods)) != len(mods) or not last:
        raise Refused(f"{v!r} isn't a key combo (examples: Enter, Escape, Tab, ctrl+a)")
    if last in NAMED_KEYS:
        return v
    if len(last) == 1 and last.isprintable() and set(mods) - {"shift"}:
        return v
    raise Refused(f"key can't type text ({v!r}); use set to put a value in a field")


def parse(raw):
    """A command message (dict or JSON text) -> a clean dict with do, target, value, timeout_s.
    Raises Refused with the reason for anything that isn't exactly a valid command."""
    if isinstance(raw, (str, bytes)):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as e:
            raise Refused(f"not JSON ({e.msg})") from None
    if not isinstance(raw, dict):
        raise Refused("a command must be a JSON object")
    if raw.get("type") != "command":
        raise Refused(f"type must be \"command\", not {raw.get('type')!r}")
    if raw.get("v") != VERSION:
        raise Refused(f"unsupported version {raw.get('v')!r} (this airlock speaks v {VERSION})")
    do = raw.get("do")
    if do not in COMMANDS:
        raise Refused(f"unknown command {do!r}; the only commands are {', '.join(COMMANDS)}")
    extra = set(raw) - {"type", "v", "do", "target", "value", "timeout_s"}
    if extra:
        raise Refused(f"unexpected field{'s' if len(extra) > 1 else ''}: {', '.join(sorted(extra))}")
    out = {"do": do, "target": None, "value": None, "timeout_s": None}
    if do == "set":
        out["target"], out["value"] = _text(raw, "target", True), _text(raw, "value", True)
    elif do == "click":
        out["target"] = _text(raw, "target", True)
    elif do == "key":
        out["value"] = _key_combo(_text(raw, "value", True))
    elif do == "wait_for":
        out["value"] = _text(raw, "value", True)
    unused = [k for k in ("target", "value") if raw.get(k) is not None and out[k] is None]
    if unused:
        raise Refused(f"'{do}' doesn't take a {unused[0]}")
    if raw.get("timeout_s") is not None:
        if do != "wait_for":
            raise Refused("only wait_for takes timeout_s")
        t = raw["timeout_s"]
        if isinstance(t, bool) or not isinstance(t, (int, float)) or not 0 < t <= WAIT_MAX_S:
            raise Refused(f"timeout_s must be a number of seconds from 0 to {WAIT_MAX_S}")
        out["timeout_s"] = float(t)
    elif do == "wait_for":
        out["timeout_s"] = float(WAIT_DEFAULT_S)
    return out


def describe(cmd):
    """Short plain text for a parsed command, for the key, Nod Dot and the log."""
    do, t, v = cmd["do"], cmd.get("target"), cmd.get("value")
    if do == "set":
        return f"set {t} to {v}"
    if do == "click":
        return f"click {t}"
    if do == "key":
        return f"press {v}"
    if do == "wait_for":
        return f"wait up to {cmd['timeout_s']:g} s for \"{v}\""
    return "screenshot of the instrument window"
