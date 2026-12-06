"""Nod rules: plain code that decides block, ask or allow for each Claude Code tool call.

Rules come from rules/default.yaml in the repo, then ~/.nod/rules.yaml if it exists. A user rule
with the same name replaces the default one (even under a different list); "off: true" removes it.

Order: a target that matches a block rule is blocked. Otherwise a target that matches an allow rule
is exempt from the ask rules. Otherwise a target that matches an ask rule goes to the key.
Anything left is allowed, which means Nod stays out of the way and Claude Code's own permissions apply.

Stdlib only, because the hook runs on every tool call. The rules files use a small part of YAML:
block mappings and lists, quoted or plain strings, true/false and [a, b] lists on one line.

Matching shell text with globs is a best effort, not a sandbox: a command built at run time
(variables, eval, scripts) can do things its text doesn't show.
"""
import fnmatch
import json
import os
import re
import shlex
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import config

ACTIONS = ("block", "ask", "allow")
MATCHERS = ("bash", "read", "write", "write_outside")
REPO_DEFAULT = Path(__file__).resolve().parents[2] / "rules" / "default.yaml"
WRITE_TOOLS = {"Write": "file_path", "Edit": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
READ_TOOLS = {"Read": "file_path", "Grep": "path"}
NOT_FILES = {"/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty"}
REDIRECTS = {">", ">>", ">|", "&>", "&>>"}
SEPARATORS = set(";|&()\n")
WRAPPERS = {"sudo", "env", "command", "exec", "nohup", "nice", "time"}
SHELLS = {"bash", "sh", "zsh", "dash"}


class RulesError(Exception):
    pass


def default_path() -> Path:
    return Path(os.environ.get("NOD_DEFAULT_RULES") or REPO_DEFAULT)


def user_path() -> Path:
    return config.HOME / "rules.yaml"


# ------------------------------------------------------------------ tiny YAML subset
def _strip_comment(line):
    quote = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i]
    return line


def _split_flow(inner):
    items, cur, quote = [], "", None
    for ch in inner:
        if quote:
            cur += ch
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote, cur = ch, cur + ch
        elif ch == ",":
            items.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip() or items:
        items.append(cur)
    return items


def _scalar(text, where):
    t = text.strip()
    if t.startswith("["):
        if not t.endswith("]"):
            raise RulesError(f"{where}: a [list] has to close on the same line")
        return [_scalar(x, where) for x in _split_flow(t[1:-1])]
    if t.startswith("{"):
        raise RulesError(f"{where}: {{...}} maps aren't supported, put one key on each line")
    if len(t) >= 2 and t[0] == t[-1] == '"':
        try:
            return json.loads(t)
        except json.JSONDecodeError as e:
            raise RulesError(f"{where}: bad quoted string ({e})") from None
    if len(t) >= 2 and t[0] == t[-1] == "'":
        return t[1:-1].replace("''", "'")
    if t in ("true", "false"):
        return t == "true"
    if t in ("null", "~", ""):
        return None
    return t


def _key(text):
    m = re.match(r"^([A-Za-z_][\w-]*):(?:\s+(.*))?$", text)
    return (m.group(1), m.group(2) or "") if m else (None, None)


def _is_item(text):
    return text == "-" or text.startswith("- ")


def _block(lines, i, indent):
    """Parse the mapping or list that starts at lines[i]. Returns (value, next index)."""
    if _is_item(lines[i][1]):
        out = []
        while i < len(lines) and lines[i][0] == indent and _is_item(lines[i][1]):
            ind, text, where = lines[i]
            rest = text[1:].lstrip()
            if not rest:
                if i + 1 < len(lines) and lines[i + 1][0] > indent:
                    val, i = _block(lines, i + 1, lines[i + 1][0])
                else:
                    val, i = None, i + 1
            elif _key(rest)[0] and rest[0] not in "'\"[":
                col = ind + len(text) - len(rest)            # "- name: x" starts a mapping at name's column
                lines[i] = (col, rest, where)
                val, i = _block(lines, i, col)
            else:
                val, i = _scalar(rest, where), i + 1
            out.append(val)
        return out, i
    out = {}
    while i < len(lines) and lines[i][0] == indent and not _is_item(lines[i][1]):
        _, text, where = lines[i]
        k, rest = _key(text)
        if k is None:
            raise RulesError(f"{where}: expected 'key: value'")
        if k in out:
            raise RulesError(f"{where}: '{k}' appears twice")
        nxt = lines[i + 1] if i + 1 < len(lines) else None
        if rest.strip():
            out[k], i = _scalar(rest, where), i + 1
        elif nxt and (nxt[0] > indent or (nxt[0] == indent and _is_item(nxt[1]))):
            out[k], i = _block(lines, i + 1, nxt[0])
        else:
            out[k], i = None, i + 1
    return out, i


def parse_yaml(text, name="rules"):
    lines = []
    for n, raw in enumerate(text.splitlines(), 1):
        lead = raw[: len(raw) - len(raw.lstrip())]
        if "\t" in lead:
            raise RulesError(f"{name}:{n}: indent with spaces, not tabs")
        body = _strip_comment(raw).rstrip()
        if body.strip():
            lines.append((len(body) - len(body.lstrip()), body.strip(), f"{name}:{n}"))
    if not lines:
        return {}
    value, i = _block(lines, 0, lines[0][0])
    if i != len(lines):
        raise RulesError(f"{lines[i][2]}: unexpected indent")
    return value


# ------------------------------------------------------------------ rules
@dataclass
class Rule:
    name: str
    action: str
    source: str
    bash: list = field(default_factory=list)
    read: list = field(default_factory=list)
    write: list = field(default_factory=list)
    write_outside: bool = False

    def describe(self):
        parts = []
        for k in ("bash", "read", "write"):
            if getattr(self, k):
                parts.append(f"{k}: " + ", ".join(getattr(self, k)))
        if self.write_outside:
            parts.append("write_outside: project")
        return "; ".join(parts)


@dataclass
class Ruleset:
    rules: list
    files: list

    def of(self, action):
        return [r for r in self.rules if r.action == action]


def _as_list(v, where):
    if v is None:
        return []
    if isinstance(v, str):
        return [v]
    if isinstance(v, list) and all(isinstance(x, str) for x in v):
        return v
    raise RulesError(f"{where}: expected a pattern or a list of patterns")


def _rules_from(doc, source):
    if doc in (None, {}):
        return [], set()
    if not isinstance(doc, dict):
        raise RulesError(f"{source}: expected the lists block, ask and allow at the top")
    out, off = [], set()
    for action, items in doc.items():
        if action not in ACTIONS:
            raise RulesError(f"{source}: unknown list '{action}' (use block, ask or allow)")
        for n, item in enumerate(_as_items(items, f"{source} {action}"), 1):
            where = f"{source} {action} #{n}"
            if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"].strip():
                raise RulesError(f"{where}: every rule needs a name")
            name = item["name"].strip()
            extra = set(item) - {"name", "off", *MATCHERS}
            if extra:
                raise RulesError(f"{where} ({name}): unknown key {', '.join(sorted(extra))}")
            if item.get("off") is True:
                off.add(name)
                continue
            wo = item.get("write_outside")
            if wo not in (None, "project"):
                raise RulesError(f"{where} ({name}): write_outside only takes 'project'")
            r = Rule(name, action, source, _as_list(item.get("bash"), where), _as_list(item.get("read"), where),
                     _as_list(item.get("write"), where), wo == "project")
            if not (r.bash or r.read or r.write or r.write_outside):
                raise RulesError(f"{where} ({name}): needs at least one of bash, read, write, write_outside")
            out.append(r)
    names = [r.name for r in out]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise RulesError(f"{source}: rule name used twice: {', '.join(dupes)}")
    return out, off


def _as_items(items, where):
    if items is None:
        return []
    if not isinstance(items, list):
        raise RulesError(f"{where}: expected a list of rules")
    return items


def load() -> Ruleset:
    """Default rules, then the user's file on top. Raises RulesError with the file and line."""
    dp, up = default_path(), user_path()
    if not dp.exists():
        raise RulesError(f"default rules not found at {dp}. Install with 'pip install -e host' "
                         "from the repo, or set NOD_DEFAULT_RULES")
    rules, _ = _rules_from(parse_yaml(dp.read_text(), dp.name), "default")
    files = [str(dp)]
    if up.exists():
        mine, off = _rules_from(parse_yaml(up.read_text(), up.name), "user")
        replaced = off | {r.name for r in mine}
        rules = [r for r in rules if r.name not in replaced] + mine
        files.append(str(up))
    return Ruleset(rules, files)


# ------------------------------------------------------------------ globs
def expand_braces(pat):
    """'a{b,c}d{,e}' -> ['abd', 'abde', 'acd', 'acde']. No nesting."""
    m = re.search(r"\{([^{}]*)\}", pat)
    if not m:
        return [pat]
    out = []
    for alt in m.group(1).split(","):
        out.extend(expand_braces(pat[:m.start()] + alt + pat[m.end():]))
    return out


def match_command(segment, patterns):
    return next((p for p in patterns for g in expand_braces(p) if fnmatch.fnmatchcase(segment, g)), None)


def match_path(path, patterns):
    """path is absolute. A pattern with no / matches the file name; ~ is your home; other relative
    patterns match the end of the path."""
    for p in patterns:
        for g in expand_braces(p):
            if "/" not in g:
                if fnmatch.fnmatchcase(os.path.basename(path), g):
                    return p
                continue
            g = os.path.expanduser(g)
            if not g.startswith("/"):
                g = "*/" + g
            if fnmatch.fnmatchcase(path, g):
                return p
    return None


# ------------------------------------------------------------------ what a tool call touches
def _abs(p, cwd):
    p = os.path.expanduser(os.path.expandvars(p))
    return os.path.normpath(p if os.path.isabs(p) else os.path.join(cwd, p))


def _norm_token(t, home):
    for h in ("${HOME}", "$HOME", home):
        if h and (t == h or t.startswith(h + "/")):
            t = "~" + t[len(h):]
            break
    if len(t) > 1 and t.endswith("/"):
        t = t.rstrip("/") or "/"
    return t


def _tokens(cmd):
    cmd = cmd.replace("\\\n", " ").replace("`", "\n")
    lex = shlex.shlex(cmd, posix=True, punctuation_chars="();<>|&\n")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        return list(lex)
    except ValueError:           # unbalanced quotes: fall back to a rough split, never skip the check
        return re.findall(r"[;&|()\n]+|[<>]+|[^\s;&|()<>]+", cmd)


def bash_facts(cmd, cwd, depth=0):
    """Split a shell command into (segments, reads, writes).
    segments: each simple command as normalized text. reads: file-like words. writes: > targets."""
    home = os.path.expanduser("~")
    segs, reads, writes, cur = [], [], [], []

    def flush():
        words = list(cur)
        cur.clear()
        while words and (re.match(r"^[A-Za-z_]\w*=", words[0]) or words[0] in WRAPPERS):
            w = words.pop(0)
            if w in WRAPPERS:
                while words and words[0].startswith("-"):
                    words.pop(0)
        if not words:
            return
        if words[0] in SHELLS and depth < 3:
            for j, w in enumerate(words[1:-1], 1):
                if w.startswith("-") and "c" in w and not w.startswith("--"):
                    s, r, wr = bash_facts(words[j + 1], cwd, depth + 1)
                    segs.extend(s)
                    reads.extend(r)
                    writes.extend(wr)
                    return
        segs.append(" ".join(_norm_token(w, home) for w in words))
        for w in words[1:]:
            if not w.startswith("-") and "://" not in w and not re.match(r"^[A-Za-z_]\w*=", w):
                reads.append(_abs(w.lstrip("@"), cwd))

    toks = _tokens(cmd)
    i = 0
    while i < len(toks):
        t = toks[i]
        if t and all(c in SEPARATORS for c in t):
            flush()
        elif t in REDIRECTS:
            if i + 1 < len(toks):
                target = _abs(toks[i + 1], cwd)
                if target not in NOT_FILES:
                    writes.append(target)
                i += 1
        elif t == "<":
            if i + 1 < len(toks):
                reads.append(_abs(toks[i + 1], cwd))
                i += 1
        elif not (t and all(c in "<>&" for c in t)):      # 2>&1 and friends are not words
            cur.append(t)
        i += 1
    flush()
    return segs, reads, writes


def facts(evt):
    tool = evt.get("tool_name", "")
    ti = evt.get("tool_input") or {}
    cwd = evt.get("cwd") or os.getcwd()
    if tool == "Bash":
        return bash_facts(ti.get("command", ""), cwd)
    if tool in WRITE_TOOLS and ti.get(WRITE_TOOLS[tool]):
        return [], [], [_abs(ti[WRITE_TOOLS[tool]], cwd)]
    if tool in READ_TOOLS and ti.get(READ_TOOLS[tool]):
        return [], [_abs(ti[READ_TOOLS[tool]], cwd)], []
    return [], [], []


def project_root(cwd):
    try:
        out = subprocess.run(["git", "-C", cwd, "rev-parse", "--show-toplevel"], capture_output=True,
                             text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        out = ""
    return os.path.realpath(out or cwd)


def _inside(path, root):
    p = os.path.realpath(path)
    return p == root or p.startswith(root.rstrip("/") + "/")


# ------------------------------------------------------------------ decide
@dataclass
class Decision:
    action: str            # block | ask | allow
    rule: str = None       # name of the rule that decided, or None when nothing matched
    matched: str = ""      # the command or path that matched

    def line(self):
        return f"{self.action}  {self.rule or '-'}" + (f"  ({self.matched})" if self.matched else "")


def check(evt, ruleset=None) -> Decision:
    rs = ruleset or load()
    segs, reads, writes = facts(evt)
    cwd = evt.get("cwd") or os.getcwd()
    roots = []

    def outside(path):
        if not roots:
            roots.append(project_root(cwd))
            if evt.get("scratchpad_dir"):        # Claude Code's own scratch folder for this session
                roots.append(os.path.realpath(evt["scratchpad_dir"]))
        return not any(_inside(path, r) for r in roots)

    def hits(rule, kind, target):
        if kind == "bash":
            return match_command(target, rule.bash)
        if kind == "read":
            return match_path(target, rule.read)
        if rule.write and match_path(target, rule.write):
            return True
        return rule.write_outside and target not in NOT_FILES and outside(target)

    targets = [("bash", s) for s in segs] + [("read", r) for r in reads] + [("write", w) for w in writes]
    asked = allowed = None
    for kind, target in targets:
        for r in rs.of("block"):
            if hits(r, kind, target):
                return Decision("block", r.name, target)
        exempt = next((r for r in rs.of("allow") if hits(r, kind, target)), None)
        if exempt:
            allowed = allowed or Decision("allow", exempt.name, target)
            continue
        if not asked:
            a = next((r for r in rs.of("ask") if hits(r, kind, target)), None)
            if a:
                asked = Decision("ask", a.name, target)
    return asked or allowed or Decision("allow")
