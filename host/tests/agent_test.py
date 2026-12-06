"""The agent (nod agent run): recipes first, the small and large models, the monthly allowance, and the
airlock rules on every command. Runs with no API key and no network, using the FakeModel.

Needs the airlock's packages (pillow, pyyaml, numpy), so run it with the airlock's Python:
    PYTHONPATH=host airlock/.venv/bin/python host/tests/agent_test.py
Tesseract isn't needed: the snapshot here is built from the fake instrument's own state, so these tests
check the agent's logic, not OCR (airlock/tests/snapshot_test.py does that). The checks of the real
Anthropic SDK path talk to a small local server that pretends to be the API (they're skipped if the
anthropic package isn't installed).
"""
import io
import json
import os
import sys
import tempfile
import threading
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[2]
HOME = tempfile.mkdtemp()
os.environ["NOD_HOME"] = HOME                      # before nod.config loads
os.environ.pop("ANTHROPIC_API_KEY", None)
sys.path[:0] = [str(REPO), str(REPO / "host")]

from airlock import profile, recipe, rules, service, snapshot  # noqa: E402
from airlock.drivers import SimDriver  # noqa: E402
from nod import client, eventlog  # noqa: E402
from nod.agent import checks, command, loop, models, router, settings, usage  # noqa: E402

P = profile.load("imagelab_sim")
R = rules.load("imagelab_sim")
TASK = "take a good UV image of the gel, nothing saturated"
IA = P.find("image_panel").info["image_at"]
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""), flush=True)


# ---------------------------------------------------------------- a snapshot without OCR
def sim_snap(drv):
    """The snapshot the airlock would read, built from the fake's state instead of the pixels."""
    def snap(frame, prof):
        a = drv.app
        sc = a.screen
        f = {"Exposure (s)": a.texts["exposure"], "Gain": a.texts["gain"], "Filter": a.filter}
        b, dl = ["Preview", "Acquire", "Save", "Export"], []
        if sc == "filter_open":
            b = ["Preview", "Export", "UV Trans", "White", "Blue"]
        if sc == "settings_menu":
            del f["Exposure (s)"]
            b = b + ["Calibration...", "Reset to defaults"]
        if sc == "calibration":
            del f["Filter"]
            b, dl = ["Preview", "Acquire", "Run dark frame", "Close"], ["Calibration"]
        if sc == "save_dialog":
            f["File name"] = a.save_name
            b, dl = ["Preview", "Acquire", "Save", "OK", "Cancel"], ["Save image as"]
        if sc == "confirm":
            b, dl = ["Preview", "Acquire", "Save", "Yes", "No"], ["Save image as", "Confirm Save As"]
        w = getattr(drv, "title", "ImageLab 4.2 (simulated)")
        img = None
        if a.image is not None and sc in ("main", "filter_open", "settings_menu"):
            img = snapshot.image_numbers(frame, IA, (255, 0, 0))
        return {"type": "snapshot", "v": 1, "window": w, "fields": f, "buttons": b, "dialogs": dl, "image": img,
                "unreadable": list(getattr(drv, "unreadable", []))}
    return snap


DRIVERS = []


def screen_text(frame, prof):
    a = DRIVERS[-1].app
    kind = {"preview": "preview (not saved)", "acquired": "acquired image"}.get(a.image_kind, "nothing yet")
    return f"{a.status} Showing {kind}"


snapshot.screen_text = screen_text                  # wait_for and 'shows' checks read this
snapshot._tess = lambda: None


class Guard:
    """Records every action on the instrument (click, type, key) and whether the airlock was handling
    a command at the time. Screenshots are only reads, so they aren't counted."""
    def __init__(self, drv, svc):
        self.inside, self.actions = False, []
        for name in ("click", "type", "key"):
            real = getattr(drv, name)

            def wrapped(*a, _real=real, _name=name):
                self.actions.append((_name, a, self.inside))
                return _real(*a)
            setattr(drv, name, wrapped)
        real_handle = svc.handle

        def handle(raw):
            self.inside = True
            try:
                return real_handle(raw)
            finally:
                self.inside = False
        svc.handle = handle

    def outside(self):
        return [a for a in self.actions if not a[2]]


def rig(answer="allow", allowance=2000, cfg_extra=None, title=None, unreadable=()):
    """A sim instrument, an airlock service with a scripted key, a usage file, settings and a log list."""
    out = tempfile.mkdtemp()
    drv = SimDriver(out_dir=out)
    if title:
        drv.title = title
    drv.unreadable = list(unreadable)
    DRIVERS.append(drv)
    asks, lines = [], []

    def ask(l1, l2, l3, detail, why):
        asks.append(l1)
        return {"decision": answer(l1) if callable(answer) else answer}
    svc = service.Service(drv, P, R, ask=ask, log=lambda **line: lines.append(dict(line, source="airlock")),
                          snap=sim_snap(drv))
    guard = Guard(drv, svc)
    cfg = settings.load(cfg_extra)
    u = usage.Usage(allowance, file=Path(tempfile.mkdtemp()) / "usage.json")
    return SimpleNamespace(drv=drv, svc=svc, asks=asks, lines=lines, guard=guard, cfg=cfg, usage=u, out=out)


def agent_for(r, model, task_checks, recipe_=None, ask_more=None, quiet=True):
    said = []
    a = loop.Agent(r.svc, model, r.cfg, r.usage, task_checks, menu=command.menu_for(P, R), recipe=recipe_,
                   replay=recipe.replay, say=lambda *x: said.append(" ".join(map(str, x))), ask_more=ask_more,
                   log=lambda **line: r.lines.append(dict(line, source="agent")),
                   screen_text=lambda snap: r.svc.visible_text(snap))
    a.said = said
    return a


def task_checks(task=TASK):
    return command.task_checks(task, None, "imagelab_sim", REPO / "airlock")


def tool(name, **inp):
    return {"tool": name, "input": inp}


GOOD = [tool("set", target="Filter", value="UV Trans"), tool("set", target="Exposure (s)", value="1.9"),
        tool("click", target="Preview"), tool("click", target="Acquire")]


def tiers(model):
    return [q["tier"] for q in model.requests]


# ================================================================ settings and checks
cfg = settings.load()
check("agent.toml: small model claude-haiku-5-5 at 1 unit, large claude-sonnet-5-5 at 20, recipe 0",
      (cfg["models"]["small"]["id"], cfg["models"]["small"]["units"], cfg["models"]["large"]["id"],
       cfg["models"]["large"]["units"], cfg["recipe"]["units"]) == ("claude-haiku-5-5", 1, "claude-sonnet-5-5", 20, 0))
code = "".join(p.read_text() for p in (REPO / "host" / "nod" / "agent").glob("*.py"))
check("no model name is written in the agent's code (they're only in agent.toml)",
      "claude-haiku" not in code and "claude-sonnet" not in code and "claude-opus" not in code)
(Path(HOME) / "agent.toml").write_text('[models.large]\nid = "claude-opus-5-5"\n[usage]\nmonthly_units = 50\n')
c2 = settings.load()
check("~/.nod/agent.toml changes just what it names", c2["models"]["large"]["id"] == "claude-opus-5-5"
      and c2["models"]["large"]["units"] == 20 and c2["usage"]["monthly_units"] == 50
      and c2["models"]["small"]["id"] == "claude-haiku-5-5")
(Path(HOME) / "agent.toml").write_text('[loop]\nmax_steps = 0\n')
try:
    settings.load()
    bad = None
except settings.SettingsError as e:
    bad = str(e)
check("a bad agent.toml value is refused with a reason", bad and "max_steps" in bad, bad)
os.remove(Path(HOME) / "agent.toml")

tc = task_checks()
check("the example task's words give four checks",
      [c.text() for c in tc] == ["Filter is UV Trans", "saturated below 0.0001", "mean between 0.09 and 0.15",
                                 'the window shows "acquired"'], [c.text() for c in tc])
check("--check forms parse", [checks.parse(t).text() for t in ("saturated below 0.0001", "mean between 0.09 0.15",
                                                                 "sharpness above 0.2", "Filter is UV Trans",
                                                                 "shows Saved gel.png")]
      == ["saturated below 0.0001", "mean between 0.09 and 0.15", "sharpness above 0.2", "Filter is UV Trans",
          'the window shows "Saved gel.png"'])
try:
    checks.parse("brightness at least 3")
    err = None
except checks.CheckError as e:
    err = str(e)
check("a --check that doesn't parse says how to write one", err and "saturated below" in err, err)
check("a task with no known words has no checks", task_checks("make some coffee") == [])

# ================================================================ recipes are used when they fit
rec, notes = command.find_recipe(TASK, recipe, P, R, "imagelab_sim", str(REPO / "recipes"))
check("recipes/gel_uv_sim.yaml fits the example task (match: uv, gel)", rec and rec.name == "gel_uv_sim", notes)
check("no recipe fits a task without its words", command.find_recipe("take a white image of the blot", recipe, P, R,
                                                                     "imagelab_sim", str(REPO / "recipes"))[0] is None)

r = rig()
fake = models.FakeModel({"small": [], "large": []})
res = agent_for(r, fake, tc, rec).run(TASK)
check("a fitting recipe runs with no model: done, and the model is never asked",
      res.status == "done" and fake.requests == [], res.message)
check("recipe steps cost 0 units", res.units == {"small": 0, "large": 0, "recipe": 0}
      and r.usage.read()["used"] == 0 and r.usage.read()["steps"]["recipe"] == 7, (res.units, r.usage.read()))
check("the recipe still waited for a tap on Acquire, Save and OK", r.asks == ["click Acquire", "click Save", "click OK"],
      r.asks)
check("the recipe's image passes the task's checks (file saved too)", os.path.exists(os.path.join(r.out, "gel_uv.png")))
check("the log says the recipe tier was chosen", any(l.get("kind") == "agent" and "tier recipe" in l["summary"]
                                                   for l in r.lines))

r = rig(answer=lambda l1: "deny" if l1 == "click Save" else "allow")
fake = models.FakeModel({"small": GOOD, "large": []})
res = agent_for(r, fake, tc, rec).run(TASK)
check("a no on the key during the recipe stops the whole run, and no model is asked",
      res.status == "stopped" and "declined" in res.message and fake.requests == [], res.message)

r = rig()
fake = models.FakeModel({"small": GOOD})
res = agent_for(r, fake, tc, None).run(TASK)
check("no recipe: the small model takes every step and the run ends when the checks pass",
      res.status == "done" and tiers(fake) == ["small"] * 4 and res.units["small"] == 4, (res.message, tiers(fake)))
check("usage.json counts 1 unit per small step", r.usage.read()["used"] == 4 and r.usage.read()["steps"]["small"] == 4)

# ================================================================ what the model gets
q = fake.requests[0]
names = [t["name"] for t in q["tools"]]
check("the model's tools are the airlock commands and unsure, nothing else",
      names == ["set", "click", "key", "wait_for", "unsure"], names)
check("no screenshot tool, and every tool is strict with no extra fields",
      "request_screenshot" not in names and all(t["strict"] and t["input_schema"]["additionalProperties"] is False
                                                for t in q["tools"]))
check("the model gets text only: the task, the checks and the snapshot as JSON",
      isinstance(q["user"], str) and TASK in q["user"] and '"fields"' in q["user"] and "Filter is UV Trans" in q["user"]
      and "base64" not in q["user"] and "PNG" not in q["user"])
check("later requests show the steps so far with their results", "set Filter to UV Trans -> ok" in fake.requests[1]["user"],
      fake.requests[1]["user"])
check("set's targets come from the profile", next(t for t in q["tools"] if t["name"] == "set")["input_schema"]
      ["properties"]["target"]["enum"] == ["Exposure (s)", "Gain", "Filter", "File name"])

# ================================================================ escalation
r = rig()
fake = models.FakeModel({"small": [tool("unsure", why="which filter is UV?")] + GOOD[1:],
                         "large": [tool("set", target="Filter", value="UV Trans")]})
res = agent_for(r, fake, tc).run(TASK)
check("the small model says unsure: the large model takes the next step, then back to small",
      res.status == "done" and tiers(fake) == ["small", "large", "small", "small", "small"], tiers(fake))
check("units: 4 small steps and 1 large step = 24", r.usage.read()["used"] == 24 and res.units == {"small": 4, "large": 20,
                                                                                                    "recipe": 0}, res.units)
check("the large model is told why it's taking the step", "the small model was unsure: which filter is UV?"
      in fake.requests[1]["user"])

r = rig()
fake = models.FakeModel({"small": [{"text": "I think the filter should change."}], "large": GOOD})
res = agent_for(r, fake, tc).run(TASK)
check("an answer with no command counts as unsure", tiers(fake)[:2] == ["small", "large"], tiers(fake))

r = rig()
fake = models.FakeModel({"small": [{"refuse": True}], "large": GOOD})
res = agent_for(r, fake, tc).run(TASK)
check("a declined request from the API also goes to the large model", tiers(fake)[:2] == ["small", "large"])

exp = [checks.parse("Exposure (s) is 1.9")]
r = rig()
bad_set = tool("set", target="Exposure (s)", value="9")
fake = models.FakeModel({"small": [bad_set, tool("set", target="Gain", value="2"), bad_set],
                         "large": [tool("set", target="Exposure (s)", value="1.9")]})
res = agent_for(r, fake, exp).run("set the exposure")
check("one failure doesn't escalate; the same command failing twice does",
      res.status == "done" and tiers(fake) == ["small", "small", "small", "large"], tiers(fake))
check("the large model is told which command failed twice",
      "set Exposure (s) to 9 failed 2 times" in fake.requests[3]["user"], fake.requests[3]["user"][-600:])

r = rig(title="Terminal")
fake = models.FakeModel({"small": [], "large": [tool("unsure", why="another window is on top")]})
res = agent_for(r, fake, tc).run(TASK)
check("the screen doesn't match the profile (another window): the large model takes the step",
      tiers(fake) == ["large"] and "doesn't match the profile" in fake.requests[0]["user"], tiers(fake))
check("the large model unsure too: the run stops and asks the person", res.status == "needs_you"
      and "another window" in res.message, res.message)
r = rig(unreadable=["Exposure (s)"])
fake = models.FakeModel({"large": [tool("unsure", why="can't read it")]})
agent_for(r, fake, tc).run(TASK)
check("a field that can't be read also goes to the large model", tiers(fake) == ["large"]
      and "couldn't read Exposure (s)" in fake.requests[0]["user"])

rt = router.Router()
rt.result("click Preview", False)
check("router: small by default and after a single failure", rt.pick() == ("small", "default"))

# ================================================================ the monthly allowance
r = rig(allowance=3)
fake = models.FakeModel({"small": GOOD})
asked = []
res = agent_for(r, fake, tc, ask_more=lambda d, need: asked.append((d["used"], need)) or 0).run(TASK)
check("when the allowance runs out the run pauses and asks", res.status == "paused" and asked == [(3, 1)],
      (res.status, asked))
check("after a no, nothing more runs: 3 steps, 3 units, Acquire never pressed",
      len(fake.requests) == 3 and r.usage.read()["used"] == 3 and r.asks == [], (len(fake.requests), r.asks))

r = rig(allowance=3)
fake = models.FakeModel({"small": GOOD})
res = agent_for(r, fake, tc, ask_more=lambda d, need: 100).run(TASK)
d = r.usage.read()
check("a yes adds units for this month and the run carries on", res.status == "done" and d["extra"] == 100
      and d["used"] == 4, (res.status, d))

r = rig(allowance=10)
fake = models.FakeModel({"small": [tool("unsure", why="?")], "large": GOOD})
asked = []
res = agent_for(r, fake, tc, ask_more=lambda d, need: asked.append(need) or 0).run(TASK)
check("a large step (20 units) with 9 left pauses before the model is asked",
      res.status == "paused" and asked == [20] and tiers(fake) == ["small"], (asked, tiers(fake)))

u = usage.Usage(100, file=Path(tempfile.mkdtemp()) / "usage.json", clock=lambda: 1795000000)   # 2026-11
u.charge("small", 60)
u.clock = lambda: 1797000000                                                                   # 2026-12
check("a new month starts from zero", u.read()["used"] == 0 and u.read()["month"] == "2026-12")
check("usage text is plain", usage.text({"month": "2026-12", "allowance": 2000, "extra": 0, "used": 37})
      == "37 of 2,000 units used in 2026-12, 1,963 left")

# ================================================================ every command passes the airlock
r = rig(answer=lambda l1: "deny" if l1 == "click Acquire" else "allow")
script = [tool("click", target="Settings"), tool("click", target="Calibration..."), tool("key", value="escape"),
          tool("key", value="delete"), tool("drag", target="Exposure (s)", value="5"),
          tool("set", target="Exposure (s)", value="40")] + GOOD
fake = models.FakeModel({"small": script, "large": [tool("click", target="Acquire")]})
res = agent_for(r, fake, tc).run(TASK)
results_by = [l for l in r.lines if l["source"] == "airlock" and l["kind"] == "result"]
cmd_lines = [l for l in r.lines if l["source"] == "airlock" and l["kind"] == "command"]
check("every command the model sent reached the airlock (one command line each)",
      len(cmd_lines) == len([q for q in fake.requests]), (len(cmd_lines), len(fake.requests)))
check("Calibration is blocked by the rules", any("calibration" in (l.get("rule") or "") and l["decision"] == "block"
                                                for l in cmd_lines), [l.get("rule") for l in cmd_lines])
check("the delete key is blocked by the rules", any(l["summary"] == "press delete" and l["decision"] == "block"
                                                   for l in cmd_lines))
check("a made-up command (drag) is refused by the airlock's protocol",
      any(l.get("rule") == "protocol" and "drag" in l["summary"] for l in cmd_lines))
check("an exposure outside the rules' range is refused", any("40" in l["summary"] and l["decision"] == "block"
                                                            for l in cmd_lines))
check("Acquire waited for a tap; the no stopped the run with nothing after it",
      res.status == "stopped" and r.asks[-1] == "click Acquire" and "declined" in res.message
      and len(fake.requests) == len(script), (res.status, r.asks, res.message))
check("the agent never touched the instrument outside the airlock", r.guard.actions and not r.guard.outside(),
      r.guard.outside())
check("Calibration never opened", r.drv.app.screen != "calibration" and not any(
      a[0] == "click" and r.drv.app.control_at(*a[1]) == "calibration" for a in r.guard.actions))

r = rig()
fake = models.FakeModel({"small": [tool("click", target="Preview")] * 40})
res = agent_for(r, fake, tc, quiet=True).run(TASK)
check("the step limit stops a run that never gets there", res.status == "step_limit" and res.steps == 30
      and "Still not met" in res.message, (res.status, res.steps))

# ================================================================ the CLI, with the FakeModel
def cli(*argv, answer="allow"):
    asks = []
    real = client.ask

    def ask(source, l1, *a, **k):
        asks.append((source, l1))
        return {"decision": answer}
    client.ask = ask
    old_init = service.Service.__init__

    def init(self, driver, prof, rules_, **kw):
        DRIVERS.append(driver)
        kw.setdefault("snap", sim_snap(driver))
        old_init(self, driver, prof, rules_, **kw)
    service.Service.__init__ = init
    buf = io.StringIO()
    try:
        from nod import cli as nod_cli
        with redirect_stdout(buf):
            rc = nod_cli.main(list(argv))
    finally:
        client.ask = real
        service.Service.__init__ = old_init
    return rc, buf.getvalue(), asks


rc, out, asks = cli("agent", "run", "--sim", TASK, "--out", tempfile.mkdtemp())
check("nod agent run --sim: the recipe fits, so it runs with no model and passes", rc == 0
      and "Recipe gel_uv_sim fits the task" in out and "Done in 7 steps" in out, out[-800:])
check("it says the FakeModel is in use because there's no key", "ANTHROPIC_API_KEY isn't set" in out)
check("the CLI's taps went through the Nod key (source airlock)", [a for a in asks] ==
      [("airlock", "click Acquire"), ("airlock", "click Save"), ("airlock", "click OK")], asks)
rc, out, asks = cli("agent", "run", "--sim", TASK, "--no-recipe", "--out", tempfile.mkdtemp())
check("--no-recipe: the FakeModel's scripted answers do the task", rc == 0 and "Done in 4 steps" in out
      and "small model (claude-haiku-5-5)" in out, out[-800:])
check("the CLI wrote the agent's lines to the event log in the same session as the airlock's",
      any(l.get("source") == "agent" and l.get("kind") == "agent" for p in eventlog.files() for l in map(json.loads, open(p)))
      and eventlog.check().ok)
Path(HOME, "agent.toml").write_text("[usage]\nmonthly_units = 2\n")
rc, out, asks = cli("agent", "run", "--sim", TASK, "--no-recipe", "--out", tempfile.mkdtemp(), answer="deny")
check("the CLI asks on the Nod key when the allowance runs out (source agent), and a no pauses it",
      rc == 1 and ("agent", "UNITS USED UP") in asks and "Paused" in out, (asks, out[-500:]))
os.remove(Path(HOME, "agent.toml"))
rc, out, _ = cli("agent", "run", "--sim", "make some coffee")
check("a task with no checks is refused before anything runs", rc == 2)
rc, out, _ = cli("agent", "usage")
check("nod agent usage prints this month's units", rc == 0 and "units used in" in out and "by tier" in out, out)

# ================================================================ the Anthropic SDK path, against a local stand-in
try:
    import anthropic  # noqa: F401
    have_sdk = True
except ImportError:
    have_sdk = False
    print("SKIP the Anthropic SDK checks: pip install anthropic to run them")

if have_sdk:
    KEY = "sk-ant-test-0000-NOT-A-REAL-KEY-7f3a9c"
    seen = []

    class API(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            auth = self.headers.get("authorization") or ""
            seen.append({"path": self.path, "key": self.headers.get("x-api-key") or auth.removeprefix("Bearer "),
                         "beta": self.headers.get("anthropic-beta"), "body": body})
            if self.server.fail:
                self.send_response(401)
                self.send_header("content-type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"type": "error", "error": {"type": "authentication_error",
                                                                         "message": "invalid x-api-key"}}).encode())
                return
            n = len(seen)
            step = GOOD[min(n - 1, 3)]
            msg = {"id": f"msg_{n}", "type": "message", "role": "assistant", "model": body["model"],
                   "content": [{"type": "tool_use", "id": f"toolu_{n}", "name": step["tool"], "input": step["input"]}],
                   "stop_reason": "tool_use", "stop_sequence": None,
                   "usage": {"input_tokens": 900, "output_tokens": 40}}
            data = json.dumps(msg).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = HTTPServer(("127.0.0.1", 0), API)
    srv.fail = False
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    os.environ["ANTHROPIC_BASE_URL"] = f"http://127.0.0.1:{srv.server_port}"
    os.environ["ANTHROPIC_API_KEY"] = KEY
    model, note = models.choose()
    check("with ANTHROPIC_API_KEY set, the agent uses Claude through the SDK", model.kind == "anthropic"
          and KEY not in note and KEY not in repr(model))
    r = rig()
    said = io.StringIO()
    with redirect_stdout(said):
        res = loop.Agent(r.svc, model, r.cfg, r.usage, tc, menu=command.menu_for(P, R), say=print,
                         log=lambda **line: r.lines.append(dict(line, source="agent")),
                         screen_text=lambda snap: r.svc.visible_text(snap)).run(TASK)
    b = seen[0]["body"]
    check("the SDK run finishes the task through the airlock", res.status == "done" and len(seen) == 4, res.message)
    check("the request: small model id from agent.toml, effort, one command per step, our five tools",
          b["model"] == "claude-haiku-5-5" and b["output_config"] == {"effort": "low"}
          and b["tool_choice"] == {"type": "auto", "disable_parallel_tool_use": True}
          and [t["name"] for t in b["tools"]] == ["set", "click", "key", "wait_for", "unsure"]
          and seen[0]["path"] == "/v1/messages", (b.get("model"), b.get("tool_choice"), seen[0]["path"]))
    check("the request is one text message: no image block, no computer use tool",
          len(b["messages"]) == 1 and isinstance(b["messages"][0]["content"], str)
          and not any(t.get("type", "").startswith("computer") for t in b["tools"]))
    check("the key came from ANTHROPIC_API_KEY", seen[0]["key"] == KEY)
    seen.clear()
    model.step("large", "s", "u", models.tools(command.menu_for(P, R), "large"), r.cfg)
    check("the large model: claude-sonnet-5-5, with the server-side fallback beta",
          seen[0]["body"]["model"] == "claude-sonnet-5-5" and seen[0]["body"].get("fallbacks") == "default"
          and "server-side-fallback-2026-07-01" in (seen[0]["beta"] or ""), (seen[0]["body"].get("model"), seen[0]["beta"]))
    srv.fail = True
    try:
        model.step("small", "s", "u", models.tools(command.menu_for(P, R), "small"), r.cfg)
        err = None
    except models.ModelError as e:
        err = str(e)
    check("a refused key gives a plain error without the key", err and "refused the key" in err and KEY not in err, err)
    srv.fail = False
    everything = said.getvalue() + json.dumps(r.lines) + r.usage.file.read_text()
    for p in Path(HOME).rglob("*"):
        if p.is_file():
            everything += p.read_text(errors="replace")
    check("the key is never printed, logged or saved (stdout, log lines, usage.json, everything in NOD_HOME)",
          KEY not in everything and KEY[10:30] not in everything)
    os.environ.pop("ANTHROPIC_API_KEY")
    os.environ.pop("ANTHROPIC_BASE_URL")
    srv.shutdown()
    check("without the key it's the FakeModel again", models.choose()[0].kind == "fake")

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
