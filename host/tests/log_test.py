"""The signed event log: an untouched log verifies, and an edited line, a deleted line, a cut-off end, a
missing day, an unsigned line and a wrong key are all caught. The private key is made on first use with
mode 600 and never shows up in any output. Export gives who approved what, and when."""
import base64
import csv
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

HOME0 = tempfile.mkdtemp()
os.environ["NOD_HOME"] = HOME0             # before nod.config loads
from nod import eventlog, sign  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""), flush=True)


def nod(home, *args, inp=None):
    return subprocess.run([sys.executable, "-m", "nod.cli", *args], input=inp, capture_output=True, text=True,
                          env=dict(os.environ, NOD_HOME=home))


# ---------------------------------------------------------------- a log over three days
check("no key exists before anything is logged", not (sign.keys_dir() / sign.PRIVATE_NAME).exists())
STATE = {"window": "ImageLab 4.2 (simulated)", "fields": {"Exposure (s)": "1.961", "Gain": "1.0", "Filter": "UV Trans"},
         "dialogs": [], "image": {"saturated": 0.0, "mean": 0.111, "sharpness": 0.314}}
eventlog.write("claude-code", "tool", "git push origin main", "ask", session="cc01", tool="Bash", cwd="/tmp", rule="git-push-main")
eventlog.write("claude-code", "answer", "approved on the key", "allow", session="cc01", tool="Bash", rule="git-push-main",
               answered_by="key")
eventlog.write("claude-code", "tool", "ls", "allow", session="cc01", tool="Bash", cwd="/tmp")
eventlog.write("airlock", "command", "set Exposure (s) to 1.961", "allow", session="al01", tool="set", rule="set-exposure")
eventlog.write("airlock", "result", "ok, verified", "allow", session="al01", tool="set", rule="set-exposure", instrument=STATE)
eventlog.write("airlock", "command", "click Acquire", "ask", session="al01", tool="click", rule="acquire")
eventlog.write("airlock", "answer", "approved on the key", "allow", session="al01", tool="click", rule="acquire", answered_by="key")
eventlog.write("airlock", "result", "ok, verified", "allow", session="al01", tool="click", rule="acquire",
               instrument=dict(STATE, image={"saturated": 0.0, "mean": 0.112, "sharpness": 0.31}))
eventlog.write("airlock", "command", "click Save", "ask", session="al01", tool="click", rule="save")
eventlog.write("airlock", "answer", "denied on the key", "block", session="al01", tool="click", rule="save", answered_by="key")
eventlog.write("airlock", "result", "failed: denied on the Nod key.", "block", session="al01", tool="click", rule="save",
               instrument=STATE)
today = eventlog.files()[0]
lines = open(today).read().splitlines()
LOG = os.path.join(HOME0, "log")
open(os.path.join(LOG, "2000-01-01.jsonl"), "w").write("\n".join(lines[:3]) + "\n")
open(os.path.join(LOG, "2000-01-02.jsonl"), "w").write("\n".join(lines[3:7]) + "\n")
open(today, "w").write("\n".join(lines[7:]) + "\n")
TODAY = today.name

keys = sign.keys_dir()
priv = keys / sign.PRIVATE_NAME
check("the key is made on first run: folder 700, private key 600, public key next to it",
      oct(keys.stat().st_mode & 0o777) == "0o700" and oct(priv.stat().st_mode & 0o777) == "0o600"
      and (keys / sign.PUBLIC_NAME).read_text().startswith("nod-log-ed25519 "))
fp = sign.current_fingerprint()
first = json.loads(lines[0])
check("each line carries a signature of its hash and the key's fingerprint", first["signer"] == fp and fp.startswith("SHA256:")
      and len(base64.b64decode(first["sig"])) == 64 and list(first) == list(eventlog.FIELDS))
check("the next run uses the same key", sign.SoftwareSigner().fingerprint == fp)


def copy():
    """A copy of the untouched log and keys to tamper with."""
    home = tempfile.mkdtemp()
    shutil.copytree(os.path.join(HOME0, "log"), os.path.join(home, "log"))
    shutil.copytree(os.path.join(HOME0, "keys"), os.path.join(home, "keys"))
    return home


def lines_of(home, day):
    return open(os.path.join(home, "log", day + ".jsonl")).read().splitlines()


def put(home, day, ls):
    open(os.path.join(home, "log", day + ".jsonl"), "w").write("".join(x + "\n" for x in ls))


def verify(home, *args):
    r = nod(home, "log", "verify", *args)
    return r.returncode, r.stdout + r.stderr


# ---------------------------------------------------------------- untouched
code, out = verify(copy())
check("an untouched log verifies", code == 0 and out.startswith("OK: 11 lines in 3 files") and fp in out
      and "(this computer)" in out, out)
check("verify --all is the same, and one day verifies on its own",
      verify(copy(), "--all")[0] == 0 and verify(copy(), "2000-01-02")[0] == 0
      and "follows the day before" in verify(copy(), "2000-01-02")[1])
check("a day with no log says so", verify(copy(), "1999-01-01")[0] == 1 and "no log for 1999-01-01" in verify(copy(), "1999-01-01")[1])

# ---------------------------------------------------------------- edited
home = copy()
ls = lines_of(home, "2000-01-02")
ls[1] = ls[1].replace('"ok, verified"', '"ok, verified (edited)"')
put(home, "2000-01-02", ls)
code, out = verify(home)
check("an edited line is caught, and named", code == 1 and "BROKEN: 2000-01-02.jsonl line 2: was changed" in out
      and "The 4 lines before it checked out" in out, out)
check("verifying another day doesn't hide it, but that day alone still checks out",
      verify(home, "2000-01-02")[0] == 1 and verify(home, "2000-01-01")[0] == 0)


def rechain(home, start_day, start_idx, change, signer=None):
    """What someone without the key would have to do: change a line, then fix every hash after it
    (and the head) so the chain looks right. Signs with signer if given, else keeps the old signatures."""
    days = sorted(p[:-6] for p in os.listdir(os.path.join(home, "log")) if p.endswith(".jsonl"))
    prev, started = None, False
    for day in days:
        out = []
        for i, raw in enumerate(lines_of(home, day)):
            x = json.loads(raw)
            if day == start_day and i == start_idx:
                started = True
                change(x)
            if started or signer:
                x["prev_hash"] = prev
                if signer:
                    x["signer"] = signer.fingerprint
                x["hash"] = eventlog.line_hash(x)
                if signer:
                    x["sig"] = signer.sign_hash(x["hash"])
            prev = x["hash"]
            out.append(json.dumps(x))
        put(home, day, out)
    json.dump({"hash": prev, "file": days[-1] + ".jsonl"}, open(os.path.join(home, "log", ".head"), "w"))


home = copy()
rechain(home, "2000-01-02", 2, lambda x: x.update(summary="click Preview"))
code, out = verify(home)
check("an edited line with every hash after it recomputed is caught by its signature",
      code == 1 and "2000-01-02.jsonl line 3: its signature doesn't match" in out, out)

# ---------------------------------------------------------------- deleted
home = copy()
ls = lines_of(home, "2000-01-02")
del ls[1]
put(home, "2000-01-02", ls)
code, out = verify(home)
check("a deleted line is caught at the line after it", code == 1 and "2000-01-02.jsonl line 2: doesn't follow" in out, out)
home = copy()
put(home, TODAY[:-6], lines_of(home, TODAY[:-6])[:-1])
code, out = verify(home)
check("a line cut off the end is caught", code == 1 and "cut off the end" in out, out)
home = copy()
os.remove(os.path.join(home, "log", "2000-01-02.jsonl"))
code, out = verify(home)
check("a whole missing day is caught", code == 1 and f"{TODAY} line 1: doesn't follow" in out, out)
home = copy()
os.remove(os.path.join(home, "log", "2000-01-01.jsonl"))
code, out = verify(home)
check("a missing first day is caught", code == 1 and "2000-01-02.jsonl line 1: the log's first line says a line came before it"
      in out, out)
home = copy()
os.remove(os.path.join(home, "log", ".head"))
check("a missing record of the last line is reported", verify(home)[0] == 1 and ".head is missing" in verify(home)[1])

# ---------------------------------------------------------------- unsigned, and wrong keys
home = copy()
ls = lines_of(home, "2000-01-01")
x = json.loads(ls[2])
x["sig"] = x["signer"] = None
x["hash"] = eventlog.line_hash(x)
ls[2] = json.dumps(x)
put(home, "2000-01-01", ls)
rechain(home, "2000-01-01", 2, lambda x: None)
code, out = verify(home)
check("an unsigned line is caught", code == 1 and "2000-01-01.jsonl line 3: isn't signed" in out, out)

other = sign.SoftwareSigner(tempfile.mkdtemp())
home = copy()
rechain(home, "2000-01-01", 0, lambda x: None, signer=other)
code, out = verify(home)
check("a log re-signed with another key (a whole consistent forgery) is caught",
      code == 1 and "2000-01-01.jsonl line 1: was signed by key " + other.fingerprint in out
      and "isn't one of this computer's log keys" in out, out)
home = copy()
ls = lines_of(home, "2000-01-02")
x = json.loads(ls[0])
x["sig"] = other.sign_hash(x["hash"])            # signed by another key, but still claiming ours
ls[0] = json.dumps(x)
put(home, "2000-01-02", ls)
code, out = verify(home)
check("a signature from the wrong key, claiming the right one, is caught",
      code == 1 and "2000-01-02.jsonl line 1: its signature doesn't match key " + fp in out, out)
home = copy()
shutil.rmtree(os.path.join(home, "keys"))
shutil.copytree(other._dir, os.path.join(home, "keys"))
code, out = verify(home)
check("verifying with a different computer's key fails on the first line", code == 1 and "line 1: was signed by key" in out, out)

home = copy()
k = os.path.join(home, "keys")
os.rename(os.path.join(k, sign.PUBLIC_NAME), os.path.join(k, "old-2026.pub"))
os.rename(os.path.join(k, sign.PRIVATE_NAME), os.path.join(tempfile.mkdtemp(), "gone"))
nod(home, "hook", "claude", inp=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                             "tool_input": {"command": "ls"}, "cwd": "/tmp", "session_id": "s2"}))
code, out = verify(home)
new_fp = sign.current_fingerprint(k)
check("after a new key is made, old lines verify while the old .pub is kept", code == 0 and new_fp != fp
      and fp in out and new_fp in out and "OK: 12 lines" in out, out)

# ---------------------------------------------------------------- a key other users can read
home = copy()
os.chmod(os.path.join(home, "keys", sign.PRIVATE_NAME), 0o644)
r = nod(home, "hook", "claude", inp=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                                 "tool_input": {"command": "ls"}, "cwd": "/tmp", "session_id": "s3"}))
code, out = verify(home)
check("a private key other users can read isn't used: the line is still logged, unsigned, and verify says so",
      r.returncode == 0 and code == 1 and f"{TODAY} line 5: isn't signed" in out, out)
try:
    sign.SoftwareSigner(os.path.join(home, "keys"))
    msg = ""
except sign.SignerError as e:
    msg = str(e)
check("and the reason is plain", "can be read by other users (mode 644)" in msg and "chmod 600" in msg, msg)

# ---------------------------------------------------------------- export
home = copy()
r = nod(home, "log", "export", "--session", "al01", "--format", "md")
md = r.stdout
check("export md: who approved what and when", r.returncode == 0 and "# Nod log: session al01" in md
      and "click Acquire: **approved with a tap on the Nod key** (rule acquire)" in md
      and "click Save: **denied with a tap on the Nod key** (rule save)" in md, md)
check("export md: settings and image numbers for the airlock", "Exposure (s) 1.961, Gain 1.0, Filter UV Trans" in md
      and "saturated 0, mean 0.112, sharpness 0.31" in md)
check("export md: ends with a verification line", md.strip().splitlines()[-1].startswith("Verification: OK")
      and "11 lines in 3 files" in md and fp in md, md[-400:])
r = nod(home, "log", "export", "--session", "al01", "--format", "csv")
rows = list(csv.reader(io.StringIO(r.stdout)))
check("export csv: one row per line with the image numbers, and the verification last",
      r.returncode == 0 and rows[0][:3] == ["time_utc", "source", "session"] and len(rows) == 1 + 8 + 1
      and rows[2][rows[0].index("mean")] == "0.111" and rows[-1][0] == "verification" and "OK" in rows[-1][5], str(rows[:3]))
pdf_path = os.path.join(home, "s.pdf")
r = nod(home, "log", "export", "--session", "al01", "--format", "pdf", "--out", pdf_path)
data = open(pdf_path, "rb").read()
check("export pdf: a PDF with the same report", r.returncode == 0 and data.startswith(b"%PDF-1.4") and data.rstrip().endswith(b"%%EOF")
      and b"approved with a tap on the Nod key" in data and b"Verification: OK" in data and b"mean 0.111" in data)
r = nod(home, "log", "export", "--session", "cc01", "--format", "md")
check("export works for Claude Code sessions too", r.returncode == 0 and "Bash: git push origin main: **approved with a tap" in r.stdout)
check("an unknown session says so", nod(home, "log", "export", "--session", "zz99", "--format", "md").returncode == 1)
ls = lines_of(home, "2000-01-01")
ls[0] = ls[0].replace("git push origin main", "git status")
put(home, "2000-01-01", ls)
r = nod(home, "log", "export", "--session", "al01", "--format", "md")
check("exporting from a broken log says FAILED at the end and exits 1", r.returncode == 1
      and "Verification: FAILED" in r.stdout and "2000-01-01.jsonl line 1" in r.stdout, r.stdout[-300:])
r = nod(copy(), "log", "sessions")
check("nod log sessions lists the sessions", "cc01" in r.stdout and "al01" in r.stdout and "airlock" in r.stdout, r.stdout)

# ---------------------------------------------------------------- the private key never shows
pem = priv.read_bytes()
body = b"".join(pem.splitlines()[1:-1]).decode()
from cryptography.hazmat.primitives import serialization  # noqa: E402
raw = serialization.load_pem_private_key(pem, None).private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                                                  serialization.NoEncryption())
secrets_ = [body, base64.b64encode(raw).decode(), raw.hex()]
seen = [verify(copy())[1], nod(copy(), "log", "export", "--session", "al01", "--format", "md").stdout,
        nod(copy(), "log", "export", "--session", "al01", "--format", "csv").stdout, data.decode("latin-1"),
        repr(sign.default_signer()), msg] + [open(p).read() for p in eventlog.files()] + [open(os.path.join(LOG, ".head")).read()]
check("the private key never appears in the log, verify, export, errors or repr",
      not any(s in text for s in secrets_ for text in seen))

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
