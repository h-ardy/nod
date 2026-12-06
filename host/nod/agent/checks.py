"""A task's checks: what has to be true on the instrument screen for the task to be done.

They come from --check options, or from the instrument's task words (airlock/tasks/<profile>.yaml),
and they're checked on a fresh snapshot before every step. All passing ends the run.

    saturated below 0.0001     mean between 0.09 0.15     sharpness above 0.2
    Filter is UV Trans         shows acquired
"""
import re
from dataclasses import dataclass

METRICS = ("saturated", "mean", "sharpness")


class CheckError(ValueError):
    pass


@dataclass
class Check:
    kind: str              # metric | field | shows
    name: str = ""         # the metric or field
    lo: float = None
    hi: float = None
    value: str = ""        # field value, or the text for shows
    source: str = ""       # where it came from, for the printout

    def text(self):
        if self.kind == "field":
            return f"{self.name} is {self.value}"
        if self.kind == "shows":
            return f'the window shows "{self.value}"'
        if self.lo is not None and self.hi is not None:
            return f"{self.name} between {self.lo:g} and {self.hi:g}"
        return f"{self.name} below {self.hi:g}" if self.hi is not None else f"{self.name} above {self.lo:g}"

    def passes(self, snap, screen_text=None):
        """(True or False, what was seen)."""
        if self.kind == "metric":
            image = snap.get("image") or {}
            if self.name not in image:
                return False, "no image on screen"
            v = image[self.name]
            ok = (self.lo is None or (v >= self.lo if self.hi is not None else v > self.lo)) and \
                 (self.hi is None or (v <= self.hi if self.lo is not None else v < self.hi))
            return ok, f"{self.name} {v:g}"
        if self.kind == "field":
            seen = (snap.get("fields") or {}).get(self.name)
            if seen is None:
                return False, f"{self.name} isn't showing"
            return _same(seen, self.value), f"{self.name} shows {seen}"
        want = " ".join(self.value.lower().split())
        found = want in (screen_text or "")
        return found, "on screen" if found else "not on screen"


def _same(a, b):
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return " ".join(str(a).split()) == " ".join(str(b).split())


def _num(where, v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise CheckError(f"{where}: {v!r} isn't a number")
    return float(v)


def from_dict(d, source=""):
    """{saturated: {below: 0.0001}} | {field: Filter, is: UV Trans} | {shows: acquired}"""
    if not isinstance(d, dict):
        raise CheckError(f"{source}: a check is a mapping")
    if "field" in d:
        if set(d) != {"field", "is"} or not str(d["is"]).strip():
            raise CheckError(f"{source}: a field check is {{field: NAME, is: VALUE}}")
        return Check("field", str(d["field"]), value=str(d["is"]), source=source)
    if "shows" in d:
        if set(d) != {"shows"} or not str(d["shows"]).strip():
            raise CheckError(f"{source}: a shows check is {{shows: TEXT}}")
        return Check("shows", value=str(d["shows"]), source=source)
    if len(d) != 1 or next(iter(d)) not in METRICS:
        raise CheckError(f"{source}: can't check {', '.join(map(str, d))} (image numbers: {', '.join(METRICS)})")
    metric, rule = next(iter(d.items()))
    if not isinstance(rule, dict) or len(rule) != 1:
        raise CheckError(f"{source}: {metric} needs one of below, above, between")
    how, v = next(iter(rule.items()))
    if how == "below":
        return Check("metric", metric, hi=_num(source, v), source=source)
    if how == "above":
        return Check("metric", metric, lo=_num(source, v), source=source)
    if how == "between" and isinstance(v, list) and len(v) == 2:
        lo, hi = _num(source, v[0]), _num(source, v[1])
        if lo > hi:
            raise CheckError(f"{source}: between {lo:g} and {hi:g} is the wrong way round")
        return Check("metric", metric, lo=lo, hi=hi, source=source)
    raise CheckError(f"{source}: {metric} needs below X, above X or between [X, Y]")


def parse(text):
    """One --check option: 'saturated below 0.0001', 'mean between 0.09 0.15', 'Filter is UV Trans',
    'shows Saved gel.png'."""
    t = " ".join(str(text).split())
    words = t.split(" ")
    src = f"--check {t!r}"
    try:
        if words[0].lower() in METRICS and len(words) >= 3:
            how = words[1].lower()
            if how == "between" and len(words) == 4:
                return from_dict({words[0].lower(): {"between": [float(words[2]), float(words[3])]}}, src)
            if how in ("below", "above") and len(words) == 3:
                return from_dict({words[0].lower(): {how: float(words[2])}}, src)
        if words[0].lower() == "shows" and len(words) >= 2:
            return from_dict({"shows": t.split(" ", 1)[1].strip('"')}, src)
        m = re.match(r"^(.+?) is (.+)$", t)
        if m:
            return from_dict({"field": m.group(1), "is": m.group(2)}, src)
    except ValueError as e:
        raise CheckError(f"{src}: {e}") from None
    raise CheckError(f"{src}: write it like 'saturated below 0.0001', 'mean between 0.09 0.15', "
                     "'Filter is UV Trans' or 'shows acquired'")


def words(text):
    return {w for w in re.findall(r"[a-z0-9]+", str(text).lower())}


def has_words(task_words, want):
    """Every word in want is in the task (a plural s doesn't matter)."""
    def one(w):
        w = w.lower()
        return w in task_words or w + "s" in task_words or (w.endswith("s") and w[:-1] in task_words)
    return all(one(w) for w in want)


def from_phrases(task, phrases, source=""):
    """Checks for every phrase whose words are all in the task. phrases: [{words: [...], check: {...}}]."""
    tw, out = words(task), []
    for i, p in enumerate(phrases or [], 1):
        if not isinstance(p, dict) or not isinstance(p.get("words"), list) or not p["words"]:
            raise CheckError(f"{source} phrase {i}: needs words: [...] and check: {{...}}")
        if not all(isinstance(w, str) for w in p["words"]):
            raise CheckError(f"{source} phrase {i}: every word must be text. Put quotes around yes, no, on and off "
                             "(without them YAML reads true or false)")
        if has_words(tw, p["words"]):
            c = from_dict(p.get("check"), f"{source} phrase {i}")
            c.source = "from the words " + " ".join(p["words"])
            if all(c.text() != o.text() for o in out):
                out.append(c)
    return out


def evaluate(checks, snap, screen_text=None):
    """(all pass, [(check, passed, what was seen)])."""
    rows = [(c, *c.passes(snap, screen_text)) for c in checks]
    return all(r[1] for r in rows), rows
