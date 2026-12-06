"""The airlock: takes one command at a time, checks it against the instrument rules, gets a tap when the
rules ask for one, runs it through the driver, and checks a fresh snapshot to see that it really happened.

    svc = Service(SimDriver(), profile.load("imagelab_sim"), rules.load("imagelab_sim"))
    res = svc.handle({"type": "command", "v": 1, "do": "set", "target": "Exposure (s)", "value": "1.4"})
    res.message   -> {"type": "result", "v": 1, "ok": true, "verified": true, "reason": null}
    res.image     -> the approved screenshot (PIL image) for request_screenshot, else None

For each command:
  1. protocol.parse: anything that isn't one of the five commands is refused.
  2. a snapshot of the screen, then the rules: block refuses. request_screenshot always asks.
  3. the target has to be on screen right now (and a dropdown value has to be one of its options).
  4. ask: an approval request goes through the Nod daemon, so it shows on the key and in Nod Dot. Only a
     tap runs it. A double tap, no answer in time, or no daemon refuses it. After a tap the screen is
     read and checked again, in case it changed while waiting.
  5. run it: set = click the field, select all, type the value, press Enter (or the profile's commit key,
     or nothing where Enter would press a dialog's button). A dropdown: open it, check the list opened,
     click the option. click, key and request_screenshot do just that.
  6. a new snapshot confirms it: the field shows the new value, the dialog a click opens is open, or at
     least the screen changed. ok false means the check saw it fail; verified false means it couldn't
     be confirmed.
Every command, answer and result goes into the Nod event log with source "airlock" (spec/formats.md).
"""
import os
import secrets
import sys
import time
from dataclasses import dataclass

from . import protocol, rules as rules_mod, snapshot as snapshot_mod
from .protocol import Refused


@dataclass
class Outcome:
    message: dict          # the result message
    image: object = None   # approved screenshot, cropped to the instrument window


def _nod():
    """The nod host package (client, config, eventlog): installed, or from the repo next to airlock/."""
    try:
        import nod.client  # noqa: F401
    except ImportError:
        host = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "host")
        if os.path.isdir(host) and host not in sys.path:
            sys.path.insert(0, host)
    from nod import client, config, eventlog
    return client, config, eventlog


def _clip(s, n):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n - 1] + "~"


class Service:
    def __init__(self, driver, prof, rules, *, ask=None, log=None, snap=None, settle=0.0, verify_tries=2,
                 on_ask=None, session=None):
        """ask(l1, l2, l3, detail, why) -> daemon answer dict; log(**line) writes one event log line;
        snap(frame, prof) -> snapshot dict. All three default to the real thing. on_ask(text) is called
        just before waiting for a tap (the console prints it)."""
        problems = rules_mod.check_profile(rules, prof)
        if problems:
            raise rules_mod.RulesError(f"{os.path.basename(rules.path)} doesn't fit the profile: " + "; ".join(problems))
        self.drv, self.prof, self.rules = driver, prof, rules
        self._ask, self._log_fn, self._snap = ask or self._nod_ask, log or self._nod_log, snap or snapshot_mod.snapshot
        self.settle, self.verify_tries, self.on_ask = settle, max(1, verify_tries), on_ask
        self.session = session or secrets.token_hex(2)
        self.last = None             # the most recent snapshot this airlock took
        self.last_answer = None      # the key's answer to the last command that asked: allow, deny, timeout, ...

    # ---------------------------------------------------------------- plumbing
    def _nod_ask(self, l1, l2, l3, detail, why):
        client, config, _ = _nod()
        # wait a little past the daemon's own expiry, so a request nobody answers comes back as "timeout"
        return client.ask("airlock", l1, l2, l3, False, wait=config.load()["ask_ttl"] + 2, detail=detail, why=why)

    def _nod_log(self, **line):
        _, _, eventlog = _nod()
        eventlog.write("airlock", session=self.session, **line)

    def state(self):
        """What the screen showed at the last snapshot, for result lines in the log."""
        s = self.last
        if not s:
            return None
        return {"window": s.get("window"), "fields": s.get("fields"), "dialogs": s.get("dialogs"), "image": s.get("image")}

    def log(self, kind, summary, decision, tool=None, rule=None, answered_by=None):
        extra = {"instrument": self.state()} if kind == "result" else {}
        try:
            self._log_fn(kind=kind, summary=summary, decision=decision, tool=tool, rule=rule, answered_by=answered_by,
                         **extra)
        except Exception:  # noqa: BLE001  a logging problem must never turn a refusal into a run
            pass

    def snap(self):
        self.last = self._snap(self.drv.screenshot(), self.prof)
        return self.last

    def _wait(self):
        if self.settle:
            time.sleep(self.settle)

    def _click(self, region):
        x, y = region.center
        self.drv.click(self.prof.origin[0] + x, self.prof.origin[1] + y)

    def _window_bytes(self):
        return snapshot_mod.window(self.drv.screenshot(), self.prof).tobytes()

    # ---------------------------------------------------------------- what's on screen
    def _labels(self, region):
        return region.info.get("label", region.name)

    def open_screens(self, snap):
        return {"main"} | {s for s in self.prof.regions if s != "main" and rules_mod.area_open(self.prof, s, snap)}

    def find(self, snap, label, kinds):
        """The region with this label on a screen that is open now, top-most first, or None."""
        open_now = self.open_screens(snap)
        hits = [r for s in self.prof.regions if s in open_now for r in self.prof.regions[s].values()
                if r.kind in kinds and self._labels(r) == label]
        hits.sort(key=lambda r: r.screen == "main")          # a popup or dialog sits above main
        return hits[0] if hits else None

    def precheck(self, cmd, snap):
        """Why the command can't run on this screen, or None."""
        do, target = cmd["do"], cmd.get("target")
        if do in ("set", "click"):
            kinds = ("field", "dropdown") if do == "set" else ("button", "menu", "checkbox")
            r = self.find(snap, target, kinds)
            if r is None:
                return f"there's no {'field' if do == 'set' else 'button or menu'} called {target!r} on screen"
            on_top = self.open_screens(snap) - {"main"}
            if on_top and r.screen not in on_top:
                # a click outside an open list or dialog only closes it (or does nothing), so the command
                # wouldn't do what it says. Better to say so than to report a change that didn't happen.
                names = " and ".join(sorted(rules_mod.screen_name(self.prof, s) for s in on_top))
                return f"{names} is open, so {target} can't be used now. Close it first (Escape, Cancel or Close)"
        if do == "set":
            if target not in snap["fields"]:
                return f"{target} can't be read right now, so a change couldn't be checked"
            if r.kind == "dropdown" and cmd["value"] not in r.info.get("options", []):
                return f"{target} has no option {cmd['value']!r} (options: {', '.join(r.info.get('options', []))})"
            if r.kind == "dropdown" and not r.info.get("opens"):
                return f"the profile doesn't say where {target}'s list opens"
        elif do == "click":
            if r.kind == "button" and target not in snap["buttons"]:
                return f"{target} isn't showing on screen right now"
            if r.info.get("disabled"):
                return f"{target} is disabled"
        return None

    # ---------------------------------------------------------------- one command
    def handle(self, raw) -> Outcome:
        self.last_answer = None
        try:
            cmd = protocol.parse(raw)
        except Refused as e:
            do = raw.get("do") if isinstance(raw, dict) else None
            tool = _clip(do, 40) if isinstance(do, str) else None
            self.log("command", _clip(f"refused: {e}", 200), "block", tool=tool, rule="protocol")
            msg = protocol.result(False, False, f"refused: {e}")
            self.log("result", _clip(f"failed: refused: {e}", 200), "block", tool=tool, rule="protocol")
            return Outcome(msg)
        what = protocol.describe(cmd)
        try:
            snap = self.snap()
        except Exception as e:  # noqa: BLE001  can't see the screen: nothing may run
            return self._refuse(cmd, what, None, f"couldn't read the screen: {e}", log_command=True)
        dec = rules_mod.check(self.rules, cmd, snap, self.prof)
        if cmd["do"] == "request_screenshot" and dec.action == "allow":
            dec = rules_mod.Decision("ask", dec.rule, "a screenshot always needs a tap")
        self.log("command", what, dec.action, tool=cmd["do"], rule=dec.rule)
        if dec.action == "block":
            return self._refuse(cmd, what, dec, f"blocked by rule '{dec.rule}': {dec.why}")
        problem = self.precheck(cmd, snap)
        if problem:
            return self._refuse(cmd, what, dec, problem)
        if dec.action == "ask":
            refused = self._get_tap(cmd, what, dec, snap)
            if refused:
                return refused
            snap = self.snap()                       # the screen may have changed while waiting for the tap
            again = rules_mod.check(self.rules, cmd, snap, self.prof)
            if again.action == "block":
                return self._refuse(cmd, what, again, f"blocked by rule '{again.rule}' after the tap: {again.why}")
            problem = self.precheck(cmd, snap)
            if problem:
                return self._refuse(cmd, what, dec, f"the screen changed while waiting for the tap: {problem}")
        try:
            out = getattr(self, "_do_" + cmd["do"])(cmd, snap)
        except Exception as e:  # noqa: BLE001  a driver failure is a failed command, not a crash
            out = Outcome(protocol.result(False, False, f"the driver failed: {e}"))
        m = out.message
        summary = ("ok, verified" if m["verified"] else "ok, not verified") if m["ok"] else "failed"
        self.log("result", _clip(summary + (f": {m['reason']}" if m["reason"] else ""), 200), "allow",
                 tool=cmd["do"], rule=dec.rule)
        return out

    def _refuse(self, cmd, what, dec, reason, log_command=False):
        rule = dec.rule if dec else None
        if log_command:
            self.log("command", what, "block", tool=cmd["do"], rule=rule)
        self.log("result", _clip(f"failed: {reason}", 200), "block", tool=cmd["do"], rule=rule)
        return Outcome(protocol.result(False, False, reason))

    def _get_tap(self, cmd, what, dec, snap):
        """Ask on the key. Returns None if a tap approved it, else the refusal."""
        fields = ", ".join(f"{k} {v}" for k, v in snap["fields"].items())
        detail = "\n".join([
            f"Instrument: {self.rules.instrument}",
            f"Window: {snap.get('window')}",
            f"Command: {what}",
            f"Rule: {dec.rule} ({dec.why})",
            "",
            "On screen now:",
            f"  fields: {fields or '(none read)'}",
            f"  dialogs: {', '.join(snap['dialogs']) or '(none)'}",
            f"  image: {snap['image'] if snap['image'] else '(none)'}",
            f"  unreadable: {', '.join(snap['unreadable']) or '(none)'}",
        ])
        if self.on_ask:
            self.on_ask(f"{what}: waiting for a tap on the Nod key (rule '{dec.rule}')")
        try:
            res = self._ask(_clip(what, 24), _clip(fields or self.rules.instrument, 60),
                            _clip(f"RULE: {dec.rule}", 40), detail,
                            f"The instrument rules ask before this runs (rule '{dec.rule}').")
        except Exception as e:  # noqa: BLE001
            res = {"decision": "unavailable", "error": str(e)}
        d = res.get("decision")
        self.last_answer = d or "unavailable"
        if d == "allow":
            self.log("answer", "approved on the key", "allow", tool=cmd["do"], rule=dec.rule, answered_by="key")
            return None
        if d == "deny":
            note = f" Their note: {res['note']}" if res.get("note") else ""
            self.log("answer", _clip("denied on the key" + note, 200), "block", tool=cmd["do"], rule=dec.rule,
                     answered_by="key")
            return self._refuse(cmd, what, dec, "denied on the Nod key." + note)
        if d == "unavailable":
            text = "the Nod key isn't reachable (is the daemon running?), so nothing ran"
        else:
            text = f"no answer on the Nod key in time ({d}), so nothing ran"
        self.log("answer", text, "block", tool=cmd["do"], rule=dec.rule)
        return self._refuse(cmd, what, dec, text)

    # ---------------------------------------------------------------- the five commands
    def _after(self, check):
        """Snapshot until check(snap) returns (ok, verified, reason) with verified true, or tries run out."""
        out = (True, False, "couldn't check")
        for _ in range(self.verify_tries):
            self._wait()
            out = check(self.snap())
            if out[1] or not out[0]:
                break
        return Outcome(protocol.result(*out))

    def _status(self):
        """The status line, if the profile has one and it reads cleanly. For failure reasons."""
        r = self.prof.regions["main"].get("status_line")
        if not r:
            return ""
        try:
            frame = snapshot_mod.window(self.drv.screenshot(), self.prof)
            text, ok = snapshot_mod.read_text(snapshot_mod._tess(), frame.crop(r.box))
        except Exception:  # noqa: BLE001  only extra detail for a failure message
            return ""
        return f" The status line says: {text}" if ok and text else ""

    def _do_set(self, cmd, snap):
        target, value = cmd["target"], cmd["value"]
        r = self.find(snap, target, ("field", "dropdown"))
        if r.kind == "dropdown":
            self._click(r)
            self._wait()
            opened = self.snap()
            option = self.find(opened, value, ("button",))
            if option is None or option.screen != r.info["opens"] or value not in opened["buttons"]:
                if rules_mod.area_open(self.prof, r.info["opens"], opened):
                    self.drv.key("escape")
                return Outcome(protocol.result(False, False, f"{target}'s list didn't open, so nothing was picked"))
            self._click(option)
        else:
            self._click(r)
            self.drv.key("ctrl+a")
            self.drv.type(value)
            commit = r.info.get("commit", "enter")
            if commit != "none":                 # in a dialog, Enter can press the default button (Save's OK)
                self.drv.key(commit)
        numeric = "range" in r.info

        def same(read):
            if numeric:
                try:
                    return float(read) == float(value)
                except ValueError:
                    return False
            return read == value

        def check(s):
            if target in s["fields"]:
                if same(s["fields"][target]):
                    return True, True, None
                return False, False, f"{target} shows {s['fields'][target]} after setting {value}." + self._status()
            if target in s["unreadable"]:
                return True, False, f"{target} couldn't be read afterwards"
            return True, False, f"{target} isn't showing afterwards"
        return self._after(check)

    def _do_click(self, cmd, snap):
        r = self.find(snap, cmd["target"], ("button", "menu", "checkbox"))
        before = self._window_bytes()
        self._click(r)
        opens = r.info.get("opens")

        def check(s):
            if opens:
                if rules_mod.area_open(self.prof, opens, s):
                    return True, True, None
                return (False, False, f"clicked {cmd['target']}, but {rules_mod.screen_name(self.prof, opens)} didn't open."
                        + self._status())
            if self._window_bytes() != before:
                return True, True, None
            return True, False, "nothing on screen changed after the click"
        return self._after(check)

    def _do_key(self, cmd, snap):
        before = self._window_bytes()
        self.drv.key(cmd["value"])

        def check(s):
            if self._window_bytes() != before:
                return True, True, None
            return True, False, "nothing on screen changed after the key"
        return self._after(check)

    def _do_wait_for(self, cmd, snap):
        want = " ".join(cmd["value"].lower().split())
        end = time.time() + cmd["timeout_s"]
        while True:
            if want in self._visible_text(snap):
                return Outcome(protocol.result(True, True, None))
            if time.time() >= end:
                return Outcome(protocol.result(False, False, f"\"{cmd['value']}\" didn't appear within {cmd['timeout_s']:g} s"))
            time.sleep(min(0.5, max(0.0, end - time.time())))
            snap = self.snap()

    def visible_text(self, snap):
        """Every word on the instrument window (snapshot plus OCR of the rest), lower case, one line."""
        return self._visible_text(snap)

    def _visible_text(self, snap):
        frame = snapshot_mod.window(self.drv.screenshot(), self.prof)
        bits = [snap.get("window") or "", *snap["fields"].values(), *snap["buttons"], *snap["dialogs"],
                snapshot_mod.screen_text(frame, self.prof)]
        return " ".join(" ".join(bits).lower().split())

    def _do_request_screenshot(self, cmd, snap):
        img = snapshot_mod.window(self.drv.screenshot(), self.prof).copy()
        return Outcome(protocol.result(True, True, None), img)
