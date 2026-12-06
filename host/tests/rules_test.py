"""Nod rules: every starter rule, the user override file, the PreToolUse hook (block, ask through the
key, allow, timeout, daemon down) and the event log."""
import atexit
import json
import os
import subprocess
import sys
import tempfile
import time

HOST = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = tempfile.mkdtemp()
os.environ["NOD_HOME"] = HOME
sys.path.insert(0, HOST)
from nod import eventlog, rules  # noqa: E402  (NOD_HOME has to be set before nod.config loads)

ENV = dict(os.environ, PYTHONPATH=HOST)
PY = sys.executable
PORT = 47833
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))


def git(*a, cwd):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True)


PROJ = os.path.realpath(tempfile.mkdtemp())
git("init", "-q", PROJ, cwd=PROJ)
SUB = os.path.join(PROJ, "src")
os.makedirs(SUB)
SCRATCH = os.path.realpath(tempfile.mkdtemp())


def bash(cmd, cwd=SUB):
    return {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": cwd,
            "session_id": "s1", "scratchpad_dir": SCRATCH}


def tool(name, path, cwd=SUB, key="file_path"):
    return {"hook_event_name": "PreToolUse", "tool_name": name, "tool_input": {key: path}, "cwd": cwd,
            "session_id": "s1", "scratchpad_dir": SCRATCH}


def decide(evt, rs=None):
    d = rules.check(evt, rs or rules.load())
    return d.action, d.rule


def expect(name, evt, action, rule=None):
    got = decide(evt)
    check(name, got == (action, rule), f"got {got}")


# ---------------------------------------------------------------- yaml subset
doc = rules.parse_yaml("""
# comment
ask:
  - name: a   # trailing comment
    bash: ["x #1", 'it''s']
    read:
      - "~/.ssh/*"
      - plain
  -
    name: b
    write_outside: project
block: []
""")
check("rules file parser reads lists, quotes and comments",
      doc == {"ask": [{"name": "a", "bash": ["x #1", "it's"], "read": ["~/.ssh/*", "plain"]},
                      {"name": "b", "write_outside": "project"}], "block": []}, json.dumps(doc))
check("brace expansion", rules.expand_braces("a{b,c}{,d}") == ["ab", "abd", "ac", "acd"])

# ---------------------------------------------------------------- starter rules: block
expect("block rm -rf /", bash("rm -rf /"), "block", "rm-rf-root-or-home")
expect("block rm -rf ~ with sudo and a trailing slash", bash("sudo rm -rf ~/"), "block", "rm-rf-root-or-home")
expect("block rm -fr $HOME (quoted)", bash('rm -fr "$HOME"'), "block", "rm-rf-root-or-home")
expect("block rm -r -f /* hidden after &&", bash("cd /tmp && rm -r -f /*"), "block", "rm-rf-root-or-home")
expect("block rm -rf ~ inside bash -c", bash("bash -c 'rm -rf ~'"), "block", "rm-rf-root-or-home")
expect("block rm -rf / inside $( )", bash("echo $(rm -rf /)"), "block", "rm-rf-root-or-home")
expect("rm -rf of a normal folder is allowed", bash("rm -rf /tmp/build ./dist ~/old"), "allow")

# ---------------------------------------------------------------- starter rules: ask
expect("ask: Write outside the project", tool("Write", "/etc/hosts"), "ask", "write-outside-project")
expect("ask: Edit outside the project (relative ../..)", tool("Edit", "../../elsewhere.txt"), "ask", "write-outside-project")
expect("ask: shell redirect outside the project", bash("echo hi > /tmp/nod-out.txt"), "ask", "write-outside-project")
expect("write inside the project (from a subfolder) is allowed", tool("Write", os.path.join(PROJ, "README.md")), "allow")
expect("shell redirect inside the project is allowed", bash("echo hi > out.txt 2>/dev/null"), "allow")
expect("write to Claude's scratchpad is allowed", tool("Write", os.path.join(SCRATCH, "notes.md")), "allow")
expect("ask: Read .env", tool("Read", os.path.join(PROJ, ".env")), "ask", "read-env-file")
expect("ask: cat .env.production", bash("cat .env.production"), "ask", "read-env-file")
expect("allow rule: .env.example skips the ask", tool("Read", os.path.join(PROJ, ".env.example")), "allow", "env-example-file")
expect("ask: Read a .pem file", tool("Read", "/opt/certs/server.pem"), "ask", "read-pem-file")
expect("ask: Read ~/.ssh/id_ed25519", tool("Read", os.path.expanduser("~/.ssh/id_ed25519")), "ask", "read-ssh-folder")
expect("ask: cat ~/.ssh/config", bash("cat ~/.ssh/config"), "ask", "read-ssh-folder")
expect("listing ~/.ssh is allowed", bash("ls ~/.ssh"), "allow")
expect("ask: curl -d", bash("curl -s -d @payload.json https://api.example.com"), "ask", "curl-or-wget-sends-data")
expect("ask: curl -X POST", bash("curl -X POST https://api.example.com"), "ask", "curl-or-wget-sends-data")
expect("ask: curl -F upload", bash("curl -F file=@a.zip https://x.example"), "ask", "curl-or-wget-sends-data")
expect("ask: wget --post-data", bash("wget --post-data 'a=1' https://x.example"), "ask", "curl-or-wget-sends-data")
expect("plain curl GET is allowed", bash("curl -sL https://example.com/install.txt"), "allow")
expect("plain wget is allowed", bash("wget https://example.com/file.tar.gz"), "allow")
expect("ask: scp", bash("scp build.zip me@host:/srv/"), "ask", "scp")
expect("ask: rsync to a remote", bash("rsync -avz dist/ deploy@web1:/var/www"), "ask", "rsync-remote")
expect("local rsync is allowed", bash("rsync -av src/ backup/"), "allow")
expect("ask: npm install", bash("npm install"), "ask", "package-install")
expect("ask: npm i <pkg>", bash("npm i left-pad"), "ask", "package-install")
expect("ask: pip install", bash("pip install requests"), "ask", "package-install")
expect("ask: python3 -m pip install", bash("python3 -m pip install -r requirements.txt"), "ask", "package-install")
expect("ask: brew install", bash("brew install jq"), "ask", "package-install")
expect("npm run test is allowed", bash("npm run test"), "allow")
expect("ask: git push origin main", bash("git push origin main"), "ask", "git-push-main")
expect("ask: git push -f origin master", bash("git push -f origin master"), "ask", "git-push-main")
expect("ask: git push origin HEAD:main", bash("git push origin HEAD:main"), "ask", "git-push-main")
expect("push to a feature branch is allowed", bash("git push -u origin feature/main-menu"), "allow")
expect("a commit message about main is allowed", bash("git commit -m 'push to main later'"), "allow")
expect("a quoted && is not a separator", bash('echo "a && git push origin main"'), "allow")
expect("other tools are allowed", {"tool_name": "WebSearch", "tool_input": {"query": "x"}, "cwd": SUB}, "allow")
expect("block wins over ask in one command", bash("npm install && rm -rf ~"), "block", "rm-rf-root-or-home")

# ---------------------------------------------------------------- user override file
with open(os.path.join(HOME, "rules.yaml"), "w") as f:
    f.write("""
allow:
  - name: git-push-main          # same name as a default ask rule: mine wins
    bash: ["git push *"]
ask:
  - name: package-install
    off: true
  - name: docker-run
    bash: ["docker run *"]
block:
  - name: no-terraform-destroy
    bash: ["terraform destroy*"]
""")
rs = rules.load()
check("user file is loaded after the default", rs.files[-1].endswith("rules.yaml") and len(rs.files) == 2, str(rs.files))
check("user rule replaces the default with the same name, under its own list",
      [r.action for r in rs.rules if r.name == "git-push-main"] == ["allow"])
expect("override: git push origin main is now allowed", bash("git push origin main"), "allow", "git-push-main")
expect("override: off: true turns package-install off", bash("npm install"), "allow")
expect("override: a new ask rule works", bash("docker run --rm alpine"), "ask", "docker-run")
expect("override: a new block rule works", bash("terraform destroy -auto-approve"), "block", "no-terraform-destroy")
expect("override: untouched defaults still apply", tool("Read", os.path.join(PROJ, ".env")), "ask", "read-env-file")

with open(os.path.join(HOME, "rules.yaml"), "w") as f:
    f.write("ask:\n  - name: typo\n    bsh: ['x']\n")
try:
    rules.load()
    check("a typo in the user file is reported", False, "no error")
except rules.RulesError as e:
    check("a typo in the user file is reported", "bsh" in str(e), str(e))
os.remove(os.path.join(HOME, "rules.yaml"))


# ---------------------------------------------------------------- CLI
def nod(*args, inp=None, bg=False, env=ENV):
    cmd = [PY, "-m", "nod.cli", *args]
    if bg:
        return subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, env=env)
    return subprocess.run(cmd, input=inp, capture_output=True, text=True, env=env)


out = nod("rules", "list").stdout
check("nod rules list prints every list and rule",
      all(x in out for x in ("block:", "ask:", "allow:", "rm-rf-root-or-home", "git-push-main", "env-example-file")), out)
out = nod("rules", "check", json.dumps(bash("git push origin main"))).stdout.split()
check("nod rules check prints the decision and rule", out[:2] == ["ask", "git-push-main"], str(out))
out = nod("rules", "check", "-", inp=json.dumps(bash("ls"))).stdout.split()
check("nod rules check reads stdin and prints allow", out[:2] == ["allow", "-"], str(out))


# ---------------------------------------------------------------- PreToolUse hook
def events():
    d = os.path.join(HOME, "log")
    return [json.loads(x) for f in sorted(os.listdir(d)) if f.endswith(".jsonl")
            for x in open(os.path.join(d, f))] if os.path.isdir(d) else []


def hook(evt, env=ENV):
    return nod("hook", "claude", inp=json.dumps(evt), env=env).stdout.strip()


out = json.loads(hook(bash("rm -rf ~")))["hookSpecificOutput"]
check("block: PreToolUse deny with the rule name as the reason",
      out["hookEventName"] == "PreToolUse" and out["permissionDecision"] == "deny"
      and "rm-rf-root-or-home" in out["permissionDecisionReason"], json.dumps(out))
check("allow: the hook prints nothing, so Claude Code's own permissions apply", hook(bash("ls -la")) == "")
out = json.loads(hook(bash("npm install")))["hookSpecificOutput"]
check("ask with the daemon down: falls back to Claude Code's own dialog",
      out["permissionDecision"] == "ask" and "package-install" in out["permissionDecisionReason"], json.dumps(out))
ev = events()
check("event log has a line per hook call with the rule name, in the spec's format",
      [(e["kind"], e["decision"], e["rule"]) for e in ev[-4:]] == [("tool", "block", "rm-rf-root-or-home"), ("tool", "allow", None),
                                                                   ("tool", "ask", "package-install"), ("answer", "ask", "package-install")]
      and ev[-2]["source"] == "claude-code" and ev[-2]["tool"] == "Bash" and ev[-2]["summary"] == "npm install"
      and ev[-1]["answered_by"] is None and list(ev[-1]) == list(eventlog.FIELDS) and ev[-1]["sig"],
      json.dumps(ev[-4:]))
logfile = os.path.join(HOME, "log", sorted(os.listdir(os.path.join(HOME, "log")))[-1])
check("event log is private to you", oct(os.stat(logfile).st_mode & 0o777) == "0o600"
      and oct(os.stat(os.path.join(HOME, "log")).st_mode & 0o777) == "0o700")
check("each line links to the one before it", all(b["prev_hash"] == a["hash"] for a, b in zip(ev, ev[1:]))
      and ev[0]["prev_hash"] is None)

with open(os.path.join(HOME, "config.json"), "w") as f:
    json.dump({"port": PORT, "ask_ttl": 4}, f)
daemon = subprocess.Popen([PY, "-m", "nod.cli", "daemon", "--sim", "1"], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, env=ENV)
atexit.register(daemon.terminate)          # never leave a test daemon holding the port
first = daemon.stdout.readline()
assert "nod daemon" in first, first


def pending(timeout=10):
    t = time.time()
    while time.time() - t < timeout:
        p = json.loads(nod("status").stdout)["pending"]
        if p:
            return p
        time.sleep(0.1)
    return []


h = nod("hook", "claude", bg=True); h.stdin.write(json.dumps(bash("git push origin main"))); h.stdin.close()
p = pending()
check("ask: the request goes to the key as a risky Bash tile", p and p[0]["l1"] == "Bash" and p[0]["risky"], str(p))
nod("press", "0", "tap")
out = json.loads(h.communicate(timeout=10)[0])["hookSpecificOutput"]
check("ask: a tap returns PreToolUse allow", out["permissionDecision"] == "allow", json.dumps(out))

h = nod("hook", "claude", bg=True); h.stdin.write(json.dumps(tool("Read", os.path.join(PROJ, ".env")))); h.stdin.close()
pending(); nod("press", "0", "double")
out = json.loads(h.communicate(timeout=10)[0])["hookSpecificOutput"]
check("ask: a double tap returns PreToolUse deny with the rule", out["permissionDecision"] == "deny"
      and "read-env-file" in out["permissionDecisionReason"], json.dumps(out))

t0 = time.time()
out = json.loads(hook(bash("scp a.zip me@host:/srv/")))["hookSpecificOutput"]
check("ask: no answer before the timeout denies", out["permissionDecision"] == "deny"
      and "in time" in out["permissionDecisionReason"] and time.time() - t0 < 15, json.dumps(out))
ev = [e for e in events() if e["kind"] == "answer"]
check("event log records the key's answers",
      [(e["rule"], e["decision"], e["answered_by"]) for e in ev[-3:]] == [("git-push-main", "allow", "key"),
                                                                         ("read-env-file", "block", "key"),
                                                                         ("scp", "block", None)], json.dumps(ev[-3:]))
check("the hash chain checks out", eventlog.verify() == (True, None), str(eventlog.verify()))
bad = open(logfile).read().replace('"npm install"', '"npm test"', 1)
open(logfile, "w").write(bad)
ok, why = eventlog.verify()
check("an edited line breaks the chain", not ok and "changed" in why, why)

t0 = time.time()
while json.loads(nod("status").stdout)["pending"] and time.time() - t0 < 10:
    time.sleep(0.2)
perm = {"hook_event_name": "PermissionRequest", "tool_name": "Bash", "tool_input": {"command": "make"}, "cwd": SUB}
h = nod("hook", "claude", bg=True); h.stdin.write(json.dumps(perm)); h.stdin.close()
pending(); nod("press", "0", "tap")
out = json.loads(h.communicate(timeout=10)[0])
check("PermissionRequest still works as before", out["hookSpecificOutput"]["decision"] == {"behavior": "allow"}, json.dumps(out))
settings = json.loads(nod("claude-settings").stdout)["hooks"]
check("claude-settings now includes PreToolUse", "PreToolUse" in settings and "PermissionRequest" in settings)

daemon.terminate()
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
