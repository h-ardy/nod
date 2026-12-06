"""nod: command line entry point.

  nod daemon [--sim N]          run the daemon (or N fake keys in the terminal)
  nod pair                      find keys and set lane order by pressing them left to right
  nod hook claude               Claude Code hook handler (PreToolUse, PermissionRequest, Stop, Notification)
  nod rules list                print the active rules (default file, then ~/.nod/rules.yaml)
  nod rules check '<json>'      print the decision and rule for one hook event (JSON, or - for stdin)
  nod airlock snapshot --sim    print a snapshot of the fake ImageLab (needs the airlock package and Tesseract)
  nod airlock run --sim [--view]  type airlock commands by hand against the fake ImageLab
  nod airlock record --sim NAME   the same, and save the commands that ran as recipes/NAME.yaml
  nod airlock replay FILE --sim   run a recipe through the airlock, step by step
  nod agent run --sim "TASK"    let the agent do a task through the airlock (a recipe if one fits, else Claude)
  nod agent usage               this month's agent units (the allowance is in agent.toml)
  nod log verify [DATE | --all] check the event log's hash chain and signatures (all of it by default)
  nod log sessions              list sessions in the log
  nod log export --session ID --format md|csv|pdf [--out FILE]   one session: who approved what, and when
  nod git-pre-push REMOTE URL   git pre-push hook body
  nod install-git [REPO]        install the pre-push hook into a repo
  nod claude-settings           print the hooks block for ~/.claude/settings.json
  nod mcp                       chat bridge (MCP server over stdio) for Claude Desktop and other MCP chat apps
  nod demo                      try Nod Dot with no key: fake requests, your keyboard is the key
  nod ask / notify / status / press   manual and test helpers
"""
import argparse
import asyncio
import json
import os
import re
import stat
import subprocess
import sys
import time

from . import client, config, eventlog, rules, summarize

ZERO = "0" * 40


# ------------------------------------------------------------------ Claude Code
def log_event(evt, decision, rule=None):
    """One "tool" line in the event log (spec/formats.md) for a tool call the hook saw."""
    ti = evt.get("tool_input") or {}
    target = ti.get("command") or ti.get("file_path") or ti.get("notebook_path") or ti.get("url") or ti.get("path") or ""
    eventlog.write("claude-code", "tool", summarize.clip(target, 200), decision, session=evt.get("session_id"),
                   tool=evt.get("tool_name"), cwd=evt.get("cwd"), rule=rule)


def log_answer(evt, answer, rule):
    """The "answer" line after an ask: what the key said, or what happened instead."""
    decision, by, text = {
        "allow": ("allow", "key", "approved on the key"),
        "deny": ("block", "key", "denied on the key"),
        "unavailable": ("ask", None, "Nod key not reachable; Claude Code asked in its own dialog"),
    }.get(answer, ("block", None, f"no answer on the key in time ({answer})"))
    eventlog.write("claude-code", "answer", text, decision, session=evt.get("session_id"), tool=evt.get("tool_name"),
                   cwd=evt.get("cwd"), rule=rule, answered_by=by)


def _pretool(decision, reason):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                   "permissionDecisionReason": reason}}


def hook_pretool(evt):
    """Nod rules. block: deny with the rule name. ask: the key decides, no answer denies.
    allow: print nothing, so Claude Code's own permissions apply."""
    try:
        dec = rules.check(evt)
    except rules.RulesError as e:
        log_event(evt, "ask", "rules-error")
        print(json.dumps(_pretool("ask", f"Nod couldn't read its rules, so a person has to decide: {e}")))
        return 0
    if dec.action == "block":
        log_event(evt, "block", dec.rule)
        print(json.dumps(_pretool("deny", f"Blocked by Nod rule '{dec.rule}'. Don't try another way to do this; "
                                          "ask the user if it's really needed.")))
        return 0
    if dec.action != "ask":
        log_event(evt, "allow", dec.rule)
        return 0
    log_event(evt, "ask", dec.rule)
    s = summarize.claude_permission(evt)
    where = os.path.basename((evt.get("cwd") or "").rstrip("/"))
    # wait a little past the daemon's own expiry, so a request nobody answers comes back as "timeout"
    res = client.ask("claude-code", s["l1"], s["l2"], summarize.clip(f"{where}  RULE: {dec.rule}", 40), True,
                     wait=config.load()["ask_ttl"] + 2, detail=f"Nod rule: {dec.rule}\nMatched: {dec.matched}\n" + s["detail"], why=s["why"])
    d = res.get("decision")
    log_answer(evt, d, dec.rule)
    if d == "allow":
        out = _pretool("allow", f"Approved on the Nod key (rule '{dec.rule}').")
    elif d == "deny" and res.get("note"):
        out = _pretool("deny", f"The user rejected this on their Nod key (rule '{dec.rule}') and asked for a change. "
                               "Do not run it as written. Their note: " + res["note"])
    elif d == "deny":
        out = _pretool("deny", f"The user denied this on their Nod key (rule '{dec.rule}').")
    elif d == "unavailable":
        # daemon not running: a person still decides, in Claude Code's own dialog
        out = _pretool("ask", f"Nod rule '{dec.rule}' needs a person to approve this, and the Nod key isn't reachable.")
    else:
        out = _pretool("deny", f"No answer on the Nod key in time (rule '{dec.rule}'), so Nod denied it.")
    print(json.dumps(out))
    return 0


def rules_cmd(args):
    if args.action == "list":
        try:
            rs = rules.load()
        except rules.RulesError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        print("Rules from: " + ", then ".join(rs.files))
        for action in ("block", "ask", "allow"):
            print(f"\n{action}:")
            for r in rs.of(action) or []:
                print(f"  {r.name}{'  (yours)' if r.source == 'user' else ''}\n      {r.describe()}")
            if not rs.of(action):
                print("  (none)")
        return 0
    raw = sys.stdin.read() if args.event in (None, "-") else args.event
    try:
        evt = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"error: not JSON ({e})", file=sys.stderr)
        return 2
    try:
        print(rules.check(evt).line())
    except rules.RulesError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


def airlock_cmd(args):
    """The airlock lives in airlock/ next to host/. Use it if it's installed, or from the repo."""
    if not args.sim:
        print("Only --sim works so far. The hardware driver (HDMI capture, USB keyboard and mouse) comes later.",
              file=sys.stderr)
        return 2
    try:
        try:
            import airlock  # noqa: F401
        except ImportError:
            sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
        from airlock import console, profile, snapshot
        from airlock.drivers import SimDriver
    except ImportError as e:
        print(f"nod airlock needs the airlock package and its dependencies ({e}).\n"
              "From the repo: pip install -e airlock", file=sys.stderr)
        return 1
    if args.action in ("record", "replay") and not args.name:
        print(f"nod airlock {args.action} needs a {'recipe name' if args.action == 'record' else 'recipe file'}",
              file=sys.stderr)
        return 2
    try:
        if args.action == "run":
            return console.run(sim=True, out=args.out, view=args.view)
        if args.action == "record":
            return console.run(sim=True, out=args.out, view=args.view, record=args.name, force=args.force)
        if args.action == "replay":
            return console.replay(args.name, sim=True, out=args.out, view=args.view)
    except snapshot.OcrUnavailable as e:
        print(e, file=sys.stderr)
        return 1
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    drv = SimDriver(out_dir=args.out)
    try:
        snap = snapshot.snapshot(drv.screenshot(), profile.load("imagelab_sim"))
    except snapshot.OcrUnavailable as e:
        print(e, file=sys.stderr)
        return 1
    print(json.dumps(snap))
    return 0


def log_cmd(args):
    from . import eventlog, logexport, sign
    if args.action == "verify":
        if args.date and args.all:
            print("give a date or --all, not both", file=sys.stderr)
            return 2
        if args.date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.date):
            print(f"{args.date!r} isn't a date like 2026-12-05", file=sys.stderr)
            return 2
        rep = eventlog.check(args.date)
        mine = sign.current_fingerprint()
        if rep.ok and not rep.lines:
            print("The log is empty: nothing to check.")
            return 0
        if rep.ok:
            keys = ", ".join(f"{k}{' (this computer)' if k == mine else ''}" for k in sorted(rep.signers))
            scope = (f"{args.date}, which follows the day before" if args.date else
                     f"{rep.files[0][:10]} to {rep.files[-1][:10]}" if len(rep.files) > 1 else rep.files[0][:10])
            print(f"OK: {rep.lines} line{'s' if rep.lines != 1 else ''} in {len(rep.files)} file{'s' if len(rep.files) != 1 else ''} "
                  f"({scope}). Hash chain unbroken; every line signed by {keys}.")
            if rep.note:
                print(f"Note: {rep.note}.")
            return 0
        print(f"BROKEN: {rep.problem}.")
        if rep.lines:
            print(f"The {rep.lines} line{'s' if rep.lines != 1 else ''} before it checked out.")
        return 1
    if args.action == "sessions":
        rows = logexport.sessions()
        if not rows:
            print("No sessions in the log yet.")
        for first, last, sid, sources, n, what in rows:
            print(f"{first}  {sid:<10} {sources:<22} {n:>4} lines  {summarize.clip(what, 50)}")
        return 0
    if not args.session or not args.format:
        print("nod log export needs --session ID and --format md|csv|pdf", file=sys.stderr)
        return 2
    try:
        if args.format == "pdf":
            data = logexport.pdf(args.session)
        else:
            data = (logexport.markdown if args.format == "md" else logexport.csv_text)(args.session)
    except LookupError as e:
        print(e.args[0], file=sys.stderr)
        return 1
    out = args.out or (f"nod-session-{args.session}.pdf" if args.format == "pdf" else None)
    if out:
        with open(out, "wb" if isinstance(data, bytes) else "w") as f:
            f.write(data)
        print(f"Wrote {out}")
    else:
        sys.stdout.write(data)
    ok, line = logexport.verification()
    if not ok:
        print(f"Warning: {line}", file=sys.stderr)
        return 1
    return 0


def hook_claude():
    evt = json.load(sys.stdin)
    name = evt.get("hook_event_name")
    if name == "PreToolUse":
        return hook_pretool(evt)
    if name == "PermissionRequest":
        s = summarize.claude_permission(evt)
        res = client.ask("claude-code", s["l1"], s["l2"], s["l3"], s["risky"], detail=s["detail"], why=s["why"])
        d = res.get("decision")
        if d == "allow":
            out = {"behavior": "allow"}
        elif d == "deny" and res.get("note"):
            out = {"behavior": "deny", "message": "The user rejected this on their Nod key and asked for a change. "
                                                  "Do not run it as written. Their note: " + res["note"]}
        elif d == "deny":
            out = {"behavior": "deny", "message": "The user denied this on their Nod key."}
        else:
            # key offline, timed out or withdrawn: print nothing, so Claude Code shows its normal dialog
            return 0
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": out}}))
        return 0
    if name == "Stop":
        msg = (evt.get("last_assistant_message") or "").strip().splitlines()
        where = os.path.basename((evt.get("cwd") or "").rstrip("/"))
        client.notify("claude-code", "Done", summarize.clip((msg[0] if msg else where), 60))
        return 0
    if name == "Notification" and evt.get("notification_type") in ("idle_prompt", "agent_needs_input"):
        client.notify("claude-code", "Waiting for you", summarize.clip(evt.get("message", ""), 60))
        return 0
    return 0


CLAUDE_SETTINGS = {
    "hooks": {
        "PreToolUse": [{"hooks": [{"type": "command", "command": "nod hook claude", "timeout": 600}]}],
        "PermissionRequest": [{"hooks": [{"type": "command", "command": "nod hook claude", "timeout": 600}]}],
        "Stop": [{"hooks": [{"type": "command", "command": "nod hook claude", "timeout": 10}]}],
        "Notification": [{"matcher": "idle_prompt",
                          "hooks": [{"type": "command", "command": "nod hook claude", "timeout": 10}]}],
    }
}


# ------------------------------------------------------------------ git
def _git(*args, cwd=None):
    return subprocess.run(["git", *args], capture_output=True, text=True, cwd=cwd).stdout.strip()


def git_pre_push(remote, url):
    """git passes '<local ref> <local sha> <remote ref> <remote sha>' lines on stdin."""
    strict = os.environ.get("NOD_GIT_STRICT") == "1"
    repo = os.path.basename(_git("rev-parse", "--show-toplevel"))
    for line in sys.stdin.read().splitlines():
        parts = line.split()
        if len(parts) != 4:
            continue
        lref, lsha, rref, rsha = parts
        branch = rref.replace("refs/heads/", "")
        risky = False
        if lsha == ZERO:
            l2, risky = f"DELETE {branch}", True
        else:
            if rsha == ZERO:
                n = _git("rev-list", "--count", lsha, "--not", "--remotes=" + remote) or "?"
                base = None
            else:
                n = _git("rev-list", "--count", f"{rsha}..{lsha}") or "?"
                base = rsha
                if subprocess.run(["git", "merge-base", "--is-ancestor", rsha, lsha]).returncode != 0:
                    risky = True
            stat_line = _git("diff", "--shortstat", f"{base}..{lsha}") if base else ""
            plus = minus = 0
            for tok in stat_line.split(","):
                tok = tok.strip()
                if "insertion" in tok:
                    plus = int(tok.split()[0])
                if "deletion" in tok:
                    minus = int(tok.split()[0])
            l2 = f"{n} commit{'s' if n != '1' else ''} +{plus} -{minus}"
            if risky:
                l2 = "FORCE  " + l2
        if lsha == ZERO:
            detail = f"Deletes the branch {branch} on {remote} ({url})."
        else:
            rng = [lsha, "--not", "--remotes=" + remote] if rsha == ZERO else [f"{rsha}..{lsha}"]
            commits = _git("log", "--oneline", "--no-decorate", "-n", "50", *rng)
            files = _git("diff", "--stat", f"{rsha}..{lsha}") if rsha != ZERO else ""
            detail = (f"Push {branch} to {remote} ({url})\n"
                      + ("This rewrites history on the remote (force push).\n" if risky else "")
                      + "\nCommits:\n" + (commits or "(none found)") + ("\n\nFiles:\n" + files if files else ""))
        res = client.ask("git", f"{branch} to {remote}", l2, repo, risky, detail=detail)
        d = res.get("decision")
        if d == "deny":
            print(f"nod: push of {branch} denied on the key", file=sys.stderr)
            if res.get("note"):
                print(f"nod: note from the key: {res['note']}", file=sys.stderr)
            return 1
        if d != "allow":
            if strict:
                print(f"nod: key unavailable ({d}); NOD_GIT_STRICT=1 so not pushing", file=sys.stderr)
                return 1
            print(f"nod: key unavailable ({d}); pushing without it", file=sys.stderr)
    return 0


def install_git(repo):
    hooks = os.path.join(_git("rev-parse", "--git-common-dir", cwd=repo) or ".git", "hooks")
    if not os.path.isabs(hooks):
        hooks = os.path.join(repo, hooks)
    path = os.path.join(hooks, "pre-push")
    with open(path, "w") as f:
        f.write(f'#!/bin/sh\nexec "{sys.executable}" -m nod.cli git-pre-push "$@"\n')
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    print("installed", path)


# ------------------------------------------------------------------ pairing
def is_nod_name(name):
    """Keys advertise as Nod-XXXX, or Claude-Nod-XXXX in desktop-app mode."""
    name = name or ""
    return name.startswith("Nod-") or name.startswith("Claude-Nod-")


async def pair():
    from bleak import BleakScanner, BleakClient
    from .daemon import NUS_TX, NUS_RX
    print("Scanning 6 s for Nod keys ...")
    found = [d for d in await BleakScanner.discover(timeout=6) if is_nod_name(d.name)]
    if not found:
        print("No keys found. Is the daemon running? Stop it first; a key only talks to one host.")
        return 1
    print(f"Found {len(found)}. Every key now says PRESS. Press them from LEFT to RIGHT.")
    order, clients = [], []
    for d in found:
        c = BleakClient(d)
        await c.connect()
        clients.append(c)

        def cb(_ch, data, addr=d.address):
            if b'"btn"' in bytes(data) and addr not in order:
                order.append(addr)
                print(f"  lane {len(order)}: {addr}")
        await c.start_notify(NUS_TX, cb)
        await c.write_gatt_char(NUS_RX, b'{"t":"pair"}\n', response=True)
    for _ in range(240):
        if len(order) == len(found):
            break
        await asyncio.sleep(0.25)
    for c in clients:
        await c.disconnect()
    cfg = config.load()
    cfg["lanes"] = order
    config.save(cfg)
    print("Saved lane order to", config.CONFIG_PATH)
    return 0


# ------------------------------------------------------------------ main
def main(argv=None):
    p = argparse.ArgumentParser(prog="nod")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("daemon"); d.add_argument("--sim", type=int, default=0)
    sub.add_parser("pair")
    h = sub.add_parser("hook"); h.add_argument("agent", choices=["claude"])
    g = sub.add_parser("git-pre-push"); g.add_argument("remote"); g.add_argument("url")
    ig = sub.add_parser("install-git"); ig.add_argument("repo", nargs="?", default=".")
    sub.add_parser("claude-settings")
    ru = sub.add_parser("rules"); ru.add_argument("action", choices=["list", "check"])
    ru.add_argument("event", nargs="?", help="hook event JSON for 'check' (- or nothing reads stdin)")
    al = sub.add_parser("airlock"); al.add_argument("action", choices=["snapshot", "run", "record", "replay"])
    al.add_argument("name", nargs="?", help="record: the recipe name; replay: the recipe file")
    al.add_argument("--sim", action="store_true", help="use the fake ImageLab instead of real hardware")
    al.add_argument("--out", help="folder the fake instrument writes files to")
    al.add_argument("--view", action="store_true", help="also show the fake instrument's window")
    al.add_argument("--force", action="store_true", help="record: replace a recipe that already exists")
    ag = sub.add_parser("agent"); ag.add_argument("action", choices=["run", "usage"])
    ag.add_argument("task", nargs="?", help='run: what to do, like "take a good UV image of the gel, nothing saturated"')
    ag.add_argument("--sim", action="store_true", help="use the fake ImageLab instead of real hardware")
    ag.add_argument("--check", action="append", help='run: a check that means done, like "saturated below 0.0001" '
                    "(repeat it; replaces the checks from the task's words)")
    ag.add_argument("--no-recipe", action="store_true", help="run: don't use a recipe even if one fits")
    ag.add_argument("--recipes", help="run: folder of recipes (default: recipes/ in the repo)")
    ag.add_argument("--max-steps", type=int, help="run: step limit (default from agent.toml)")
    ag.add_argument("--out", help="run: folder the fake instrument writes files to")
    ag.add_argument("--view", action="store_true", help="run: also show the fake instrument's window")
    lg = sub.add_parser("log"); lg.add_argument("action", choices=["verify", "export", "sessions"])
    lg.add_argument("date", nargs="?", help="verify: one day, YYYY-MM-DD (default: the whole log)")
    lg.add_argument("--all", action="store_true", help="verify: the whole log (the default)")
    lg.add_argument("--session", help="export: the session ID (see nod log sessions)")
    lg.add_argument("--format", choices=["md", "csv", "pdf"], help="export: md, csv or pdf")
    lg.add_argument("--out", help="export: write to this file (pdf default: nod-session-ID.pdf)")
    sub.add_parser("mcp")
    a = sub.add_parser("ask")
    a.add_argument("--source", default="*"); a.add_argument("--l1", required=True)
    a.add_argument("--l2", default=""); a.add_argument("--l3", default="")
    a.add_argument("--risky", action="store_true"); a.add_argument("--wait", type=float)
    a.add_argument("--detail", default="", help="full text for the Nod Dot panel"); a.add_argument("--why", default="")
    n = sub.add_parser("notify"); n.add_argument("--source", default="*"); n.add_argument("--l1", required=True); n.add_argument("--l2", default="")
    sub.add_parser("status")
    sub.add_parser("demo")
    pr = sub.add_parser("press"); pr.add_argument("lane", type=int); pr.add_argument("kind", nargs="?", default="tap")
    args = p.parse_args(argv)

    if args.cmd == "daemon":
        from . import daemon
        asyncio.run(daemon.main(sim=args.sim))
    elif args.cmd == "pair":
        return asyncio.run(pair())
    elif args.cmd == "hook":
        return hook_claude()
    elif args.cmd == "git-pre-push":
        return git_pre_push(args.remote, args.url)
    elif args.cmd == "install-git":
        install_git(args.repo)
    elif args.cmd == "rules":
        return rules_cmd(args)
    elif args.cmd == "airlock":
        return airlock_cmd(args)
    elif args.cmd == "agent":
        from .agent import command as agent_command
        return agent_command.main(args)
    elif args.cmd == "log":
        return log_cmd(args)
    elif args.cmd == "claude-settings":
        print(json.dumps(CLAUDE_SETTINGS, indent=2))
    elif args.cmd == "mcp":
        from . import mcp_server
        mcp_server.run()
    elif args.cmd == "ask":
        res = client.ask(args.source, args.l1, args.l2, args.l3, args.risky, wait=args.wait,
                         detail=args.detail, why=args.why)
        print(res.get("decision"))
        return {"allow": 0, "deny": 1}.get(res.get("decision"), 2)
    elif args.cmd == "notify":
        print(client.notify(args.source, args.l1, args.l2))
    elif args.cmd == "demo":
        from . import demo
        return demo.main()
    elif args.cmd == "status":
        print(json.dumps(client.status(), indent=2))
    elif args.cmd == "press":
        print(client.sim_press(args.lane, args.kind))
    return 0


if __name__ == "__main__":
    sys.exit(main())
