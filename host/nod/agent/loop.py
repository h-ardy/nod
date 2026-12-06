"""The agent loop: snapshot, pick a tier, take one step through the airlock, repeat.

    1. Take a snapshot. If every check of the task passes, stop: done.
    2. If the step limit is reached, stop.
    3. Pick a tier. A recipe that fits the task runs first, with no model (0 units). Otherwise the
       router picks the small or the large model (router.py).
    4. Before a model step, check the monthly allowance. If the step would go past it, pause and ask
       the person. A no (or no answer) stops the run.
    5. Ask the model for one command, given only the text snapshot and the airlock commands as tools.
    6. Send the command to the airlock service (airlock/service.py), exactly as a person typing it
       would: it checks the rules, waits for a tap where the rules ask for one, runs it and confirms it.
       The agent never touches the instrument any other way.
    7. If the person declined a tap, or a tap couldn't be asked for, stop. The agent doesn't look for
       another way around a no.

Every tier choice, model answer and allowance question goes into the event log (source "agent",
kind "agent"), in the same session as the airlock's own lines.
"""
import json
from dataclasses import dataclass, field

from . import checks as checks_mod, models as models_mod, router as router_mod, settings as settings_mod, usage as usage_mod

STOP_ANSWERS = {"deny": "you declined it on the Nod key",
                "timeout": "nobody answered on the Nod key in time",
                "unavailable": "the Nod key couldn't be asked (is the daemon running?)"}


@dataclass
class Result:
    status: str                    # done | step_limit | stopped | paused | needs_you
    message: str
    steps: int = 0
    units: dict = field(default_factory=dict)      # tier -> units this run
    session: str = ""


@dataclass
class Step:
    n: int
    tier: str
    what: str                      # the command, or what happened
    result: str


def _clip(s, n=200):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n - 1] + "~"


class Agent:
    def __init__(self, svc, model, cfg, usage, task_checks, *, menu, recipe=None, replay=None, say=print,
                 ask_more=None, log=None, screen_text=None):
        """svc: the airlock Service. model: AnthropicModel or FakeModel. cfg: settings.load().
        usage: usage.Usage. task_checks: [checks.Check]. menu: the field and button names for the tools.
        recipe: a recipe that fits the task, or None; replay(recipe, svc, say) runs it.
        ask_more(usage dict, units needed) -> units granted (0 stops). log(**line) writes an event log line.
        screen_text(snap) -> every word on the window, for 'shows' checks."""
        self.svc, self.model, self.cfg, self.usage, self.checks = svc, model, cfg, usage, task_checks
        self.menu, self.recipe, self.replay, self.say = menu, recipe, replay, say
        self.ask_more = ask_more or (lambda d, need: 0)
        self._log = log
        self.screen_text = screen_text or (lambda snap: svc.visible_text(snap))
        self.router = router_mod.Router()
        self.history = []
        self.steps = 0
        self.units = {"small": 0, "large": 0, "recipe": 0}
        self.max_steps = cfg["loop"]["max_steps"]
        self.instrument = svc.rules.instrument

    # ---------------------------------------------------------------- plumbing
    def log(self, summary, decision="allow", tool=None, answered_by=None):
        if not self._log:
            return
        try:
            self._log(kind="agent", summary=_clip(models_mod.scrub(summary)), decision=decision, tool=tool,
                      answered_by=answered_by)
        except Exception:  # noqa: BLE001  logging must never stop or change a run
            pass

    def _end(self, status, message):
        self.say(message)
        self.log(f"run ended ({status}): {message}", "allow" if status == "done" else "block", tool="end")
        return Result(status, message, self.steps, dict(self.units), self.svc.session)

    def check(self, snap):
        need_text = any(c.kind == "shows" for c in self.checks)
        text = self.screen_text(snap) if need_text else None
        return checks_mod.evaluate(self.checks, snap, text)

    # ---------------------------------------------------------------- the loop
    def run(self, task):
        self.task = task
        self.log(f"task: {task}", tool="start")
        recipe_tried = False
        while True:
            snap = self.svc.snap()
            passed, rows = self.check(snap)
            if passed:
                seen = "; ".join(f"{c.text()} ({s})" for c, _, s in rows)
                return self._end("done", f"Done in {self.steps} step{'s' if self.steps != 1 else ''}: every check "
                                         f"passes ({seen}).")
            if self.steps >= self.max_steps:
                left = "; ".join(f"{c.text()} ({s})" for c, ok, s in rows if not ok)
                return self._end("step_limit", f"Stopped at the step limit ({self.max_steps}). Still not met: {left}.")

            if self.recipe and not recipe_tried:
                recipe_tried = True
                stop = self._run_recipe()
                if stop:
                    return stop
                continue

            tier, why = self.router.pick(router_mod.screen_problem(snap, self.svc.rules))
            cost = settings_mod.units(self.cfg, tier)
            if not self.usage.can(cost):
                stop = self._out_of_units(tier, cost)
                if stop:
                    return stop
            self.steps += 1
            self.say(f"{self.steps}. {tier} model ({self.cfg['models'][tier]['id']})"
                     + ("" if why == "default" else f", because {why}"))
            try:
                reply = self.model.step(tier, models_mod.system_prompt(tier, self.instrument),
                                        self.request(snap, rows, why), models_mod.tools(self.menu, tier), self.cfg)
            except models_mod.ModelError as e:
                return self._end("stopped", f"Stopped: couldn't ask the {tier} model: {e}")
            d = self.usage.charge(tier, cost)
            self.units[tier] += cost
            stop = self._handle_reply(tier, reply, cost, d)
            if stop:
                return stop

    def _run_recipe(self):
        r = self.recipe
        self.say(f"Recipe {r.name} fits the task (it matches {', '.join(r.match)}), so it runs with no model.")
        self.log(f"tier recipe: {r.name} matches the task ({', '.join(r.match)}), 0 units", tool="recipe")
        rep = self.replay(r, self.svc, lambda *a: self.say("   " + " ".join(map(str, a))))
        ran = rep.done + (0 if rep.ok else 1)
        self.steps += ran
        cost = settings_mod.units(self.cfg, "recipe") * ran
        self.usage.charge("recipe", cost, steps=ran)
        self.units["recipe"] += cost
        self.history.append(Step(self.steps, "recipe", f"recipe {r.name}, {ran} of {rep.total} steps",
                                 "all steps ran" if rep.ok else rep.message))
        answer = self.svc.last_answer
        if not rep.ok and answer in STOP_ANSWERS:
            return self._end("stopped", f"Stopped: the recipe needed a tap and {STOP_ANSWERS[answer]}. Nothing more ran.")
        if not rep.ok:
            self.say("The recipe stopped, so the model takes over from here.")
        return None

    def _out_of_units(self, tier, cost):
        d = self.usage.read()
        self.say(f"The monthly allowance is used up: {usage_mod.text(d)}. A {tier} model step costs {cost:g}. "
                 "Pausing to ask you.")
        self.log(f"paused: allowance used up ({d['used']:g} of {d['allowance'] + d['extra']:g} units), "
                 f"{tier} step needs {cost:g}", "ask", tool="usage")
        granted = self.ask_more(d, cost)
        if granted and granted > 0:
            d = self.usage.grant(granted)
            self.log(f"you allowed {granted:g} more units this month", "allow", tool="usage", answered_by="key")
            self.say(f"Allowed {granted:g} more units. {usage_mod.text(d)}.")
            if self.usage.can(cost):
                return None
        self.log("no more units allowed: run stopped", "block", tool="usage")
        return self._end("paused", f"Paused: the monthly allowance is used up and no more was allowed. "
                                   f"Nothing more ran. {usage_mod.text(self.usage.read())}.")

    def _handle_reply(self, tier, reply, cost, d):
        what_left = f"{cost:g} unit{'s' if cost != 1 else ''}, {d['used']:g} of {d['allowance'] + d['extra']:g} this month"
        if reply.refused or reply.tool is None or reply.tool == "unsure":
            if reply.refused:
                why = "the API declined the request"
            elif reply.tool == "unsure":
                why = str(reply.input.get("why") or "no reason given")
            else:
                why = "it answered without a command" + (f": {reply.text}" if reply.text else "")
            why = _clip(models_mod.scrub(why), 300)
            self.log(f"{tier} ({reply.model}) unsure: {why} ({what_left})", "ask", tool=tier)
            self.history.append(Step(self.steps, tier, "unsure", why))
            self.say(f"   unsure: {why}")
            if tier == "large":
                return self._end("needs_you", f"Stopped: the large model is unsure too, so this needs you. It said: {why}")
            self.router.unsure(why)
            return None

        cmd = command_from(reply.tool, reply.input)
        what = describe(cmd)
        self.log(f"{tier} ({reply.model}) picked: {what} ({what_left})", "allow", tool=tier)
        self.say(f"   -> {what}")
        out = self.svc.handle(cmd)
        m = out.message
        result = ("ok" if m["verified"] else "ok, not confirmed") if m["ok"] else "failed"
        if m.get("reason"):
            result += f": {m['reason']}"
        self.say(f"   <- {result}")
        self.history.append(Step(self.steps, tier, what, result))
        self.router.result(what, m["ok"])
        answer = self.svc.last_answer
        if answer in STOP_ANSWERS:
            return self._end("stopped", f"Stopped: {what} needed a tap and {STOP_ANSWERS[answer]}. The agent "
                                        "doesn't look for a way around that. Nothing more ran.")
        return None

    # ---------------------------------------------------------------- what the model is told
    def request(self, snap, rows, why):
        lines = [f"Task: {self.task}", "", "Checks (the run ends when all pass):"]
        lines += [f"- {c.text()}: {'passes' if ok else 'not yet'} ({seen})" for c, ok, seen in rows]
        lines += ["", "Steps so far:"]
        recent = self.history[-self.cfg["loop"].get("history", 12):]
        lines += [f"{s.n}. [{s.tier}] {s.what} -> {s.result}" for s in recent] or ["(none)"]
        if why != "default":
            lines += ["", f"You are taking this step because {why}."]
        shown = {k: snap.get(k) for k in ("window", "fields", "buttons", "dialogs", "image", "unreadable")}
        lines += ["", "The instrument window now (text snapshot):", json.dumps(shown, indent=1)]
        return "\n".join(lines)


def command_from(tool, inp):
    """A command message for the airlock. Anything odd is passed on as is, for the airlock to refuse."""
    msg = {"type": "command", "v": 1, "do": tool}
    for k in ("target", "value", "timeout_s"):
        if k in inp:
            msg[k] = inp[k]
    return msg


def describe(cmd):
    from airlock import protocol
    try:
        return protocol.describe(protocol.parse(cmd))
    except protocol.Refused:
        return _clip(f"{cmd.get('do')} " + " ".join(str(cmd[k]) for k in ("target", "value") if k in cmd), 80)

