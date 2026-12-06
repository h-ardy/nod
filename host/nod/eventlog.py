"""The Nod event log, as in spec/formats.md: one JSON object per line in ~/.nod/log/YYYY-MM-DD.jsonl.

    {"ts", "source", "session", "kind", "tool", "summary", "cwd", "decision", "rule", "answered_by",
     "instrument", "prev_hash", "hash", "sig", "signer"}

source       "claude-code" or "airlock"
kind         "tool"     a Claude Code tool call the PreToolUse hook saw
             "command"  a command the airlock was asked to run
             "answer"   what happened to an "ask": decision is then "allow" (approved) or "block"
                        (denied, or no answer in time), or "ask" again if Claude Code's own dialog took over
             "result"   what the airlock saw after running a command
             "recipe"   a recipe replay started, finished or stopped
decision     "allow" | "ask" | "block"
answered_by  "key" when a tap on a Nod key decided, else null. The Nod Dot app can never answer a
             request today, so "dot" doesn't appear yet.
instrument   airlock result lines only: what the screen showed after the command, from the snapshot
             ({"window", "fields", "dialogs", "image"}). null on every other line.
             (Not in spec/formats.md yet, like "sig" and "signer".)

Lines are chained so that editing or removing one shows: hash is the SHA-256 (hex) of the line's JSON
without its "hash" and "sig" fields, with keys sorted and no spaces (json.dumps(..., sort_keys=True,
separators=(",", ":"))). prev_hash is the hash of the line before it, across days, and null on the very
first line. sig signs the hash and signer names the key (see sign.py). check() verifies all of it.

~/.nod/log/.head holds the hash of the last line written, so lines cut off the end show too.

Days are UTC days, like the timestamps. The folder is private to you (0700, files 0600). Writing
never raises: a logging problem must not break a hook or stop the airlock from refusing something. If
the line can't be signed (no key, or a key other users can read), it is still written, unsigned, and
check() reports it.
"""
import hashlib
import json
import os
import time
from pathlib import Path

from dataclasses import dataclass, field

from . import config, sign

try:
    import fcntl
except ImportError:          # Windows: no flock. Lines still get written; two at the same instant could fork the chain.
    fcntl = None

FIELDS = ("ts", "source", "session", "kind", "tool", "summary", "cwd", "decision", "rule", "answered_by",
          "instrument", "prev_hash", "hash", "sig", "signer")
UNHASHED = ("hash", "sig")
HEAD = ".head"


def log_dir() -> Path:
    return config.LOG_DIR


def files():
    """Log files, oldest first."""
    d = log_dir()
    return sorted(d.glob("????-??-??.jsonl")) if d.exists() else []


def line_hash(line: dict) -> str:
    body = {k: v for k, v in line.items() if k not in UNHASHED}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _last_hash():
    for path in reversed(files()):
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 65536))
            tail = [x for x in f.read().splitlines() if x.strip()]
        if tail:
            try:
                return json.loads(tail[-1]).get("hash")
            except json.JSONDecodeError:
                return None            # a damaged last line: the chain breaks here, and verify() says so
    return None


def short_path(p):
    """~/Documents/GitHub/nod instead of /Users/you/Documents/GitHub/nod."""
    if not p:
        return p
    home = str(Path.home())
    return "~" + p[len(home):] if p == home or p.startswith(home + "/") else p


def write(source, kind, summary, decision, *, session=None, tool=None, cwd=None, rule=None, answered_by=None,
          instrument=None):
    """Append one signed line and return it (or None if it couldn't be written)."""
    now = time.time()
    line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "source": source, "session": session,
            "kind": kind, "tool": tool, "summary": summary, "cwd": short_path(cwd), "decision": decision,
            "rule": rule, "answered_by": answered_by, "instrument": instrument, "prev_hash": None, "hash": None,
            "sig": None, "signer": None}
    try:
        signer = sign.default_signer()
    except (sign.SignerError, OSError):
        signer = None                            # still log it, unsigned: check() will say so
    try:
        d = log_dir()
        d.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock_fd = os.open(d / ".lock", os.O_RDWR | os.O_CREAT, 0o600)
        try:
            if fcntl:
                fcntl.flock(lock_fd, fcntl.LOCK_EX)    # several hooks can write at once: keep one chain
            line["prev_hash"] = _last_hash()
            if signer:
                line["signer"] = signer.fingerprint
            line["hash"] = line_hash(line)
            if signer:
                try:
                    line["sig"] = signer.sign_hash(line["hash"])
                except Exception:  # noqa: BLE001  a signing failure must not lose the line
                    line["signer"] = None
                    line["hash"] = line_hash(line)
            path = d / time.strftime("%Y-%m-%d.jsonl", time.gmtime(now))
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a") as f:
                f.write(json.dumps(line) + "\n")
            _write_head(d, line["hash"], path.name)
        finally:
            os.close(lock_fd)
    except OSError:
        return None
    return line


def _write_head(d, h, name):
    tmp = d / f".head.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"hash": h, "file": name}, f)
    os.replace(tmp, d / HEAD)


def read(source=None):
    """Every line, oldest first (optionally only one source)."""
    out = []
    for path in files():
        for raw in open(path):
            if raw.strip():
                x = json.loads(raw)
                if source is None or x.get("source") == source:
                    out.append(x)
    return out


@dataclass
class Report:
    ok: bool
    lines: int = 0                               # lines checked
    files: list = field(default_factory=list)    # file names checked
    signers: dict = field(default_factory=dict)  # fingerprint -> lines it signed
    problem: str = None                          # the first thing wrong, in plain words
    where: tuple = None                          # (file name, line number) of the first broken line
    note: str = None                             # something worth knowing that isn't a break


def check(date=None, keys=None) -> Report:
    """Check the hash chain and every signature. date: "YYYY-MM-DD" checks that day's file (and that it
    follows the day before); None checks every file. keys: {fingerprint: public key}, default the
    *.pub files in ~/.nod/keys. Stops at the first broken line."""
    keys = sign.trusted_keys() if keys is None else keys
    allf = files()
    rep = Report(True)
    if date is not None:
        targets = [p for p in allf if p.name == f"{date}.jsonl"]
        if not targets:
            return Report(False, problem=f"there's no log for {date}")
        i = allf.index(targets[0])
        prev = _file_last_hash(allf[i - 1]) if i > 0 else None
    else:
        targets, prev = allf, None

    def broken(path, n, text):
        rep.ok, rep.where, rep.problem = False, (path.name, n), f"{path.name} line {n}: {text}"
        return rep

    for path in targets:
        rep.files.append(path.name)
        for n, raw in enumerate(open(path, encoding="utf-8", errors="replace"), 1):
            if not raw.strip():
                continue
            try:
                x = json.loads(raw)
            except json.JSONDecodeError:
                return broken(path, n, "isn't valid JSON")
            if not isinstance(x, dict) or list(x) != list(FIELDS):
                return broken(path, n, "doesn't have the log's fields (in the log's order)")
            if x["hash"] != line_hash(x):
                return broken(path, n, "was changed after it was written (its hash doesn't match)")
            if x["prev_hash"] != prev:
                what = ("the log's first line says a line came before it" if prev is None else
                        "doesn't follow the line before it")
                return broken(path, n, f"{what}: a line or a whole day's file was removed, or lines were moved")
            if not x["sig"] or not x["signer"]:
                return broken(path, n, "isn't signed")
            if x["signer"] not in keys:
                return broken(path, n, f"was signed by key {x['signer']}, which isn't one of this computer's log "
                                       f"keys ({sign.keys_dir()}/*.pub)")
            if not sign.verify_hash(keys[x["signer"]], x["hash"], x["sig"]):
                return broken(path, n, f"its signature doesn't match key {x['signer']} (signed with a different "
                                       "key, or changed)")
            prev = x["hash"]
            rep.lines += 1
            rep.signers[x["signer"]] = rep.signers.get(x["signer"], 0) + 1
    if targets and targets[-1] == allf[-1] and rep.lines:
        head = _read_head()
        if head is None:
            rep.ok, rep.problem = False, (f"{log_dir() / HEAD} is missing, so lines cut off the end of the log "
                                          "can't be ruled out")
        elif head.get("hash") != prev:
            seen = any(head.get("hash") == ln.get("hash") for ln in read())
            if seen:
                rep.note = "the record of the last line is behind the log (Nod may have stopped mid-write)"
            else:
                rep.ok, rep.where = False, (allf[-1].name, None)
                rep.problem = (f"the log ends at {allf[-1].name} line {_count(allf[-1])}, but a later line was "
                               "written: lines were cut off the end")
    return rep


def verify():
    """(True, None) if the whole log checks out, else (False, what's wrong)."""
    rep = check()
    return rep.ok, rep.problem


def _read_head():
    try:
        return json.loads((log_dir() / HEAD).read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _file_last_hash(path):
    last = None
    for raw in open(path, encoding="utf-8", errors="replace"):
        if raw.strip():
            try:
                last = json.loads(raw).get("hash")
            except (json.JSONDecodeError, AttributeError):
                last = None
    return last


def _count(path):
    return sum(1 for raw in open(path, encoding="utf-8", errors="replace") if raw.strip())
