"""The monthly allowance, in units: ~/.nod/usage.json.

A small-model step costs 1 unit, a large-model step 20, a recipe step 0 (agent.toml sets these). The
month is the calendar month in UTC; a new month starts from zero. When a step would go past the
allowance, the agent pauses and asks. If you say yes, the extra units are added to this month only.

    {"v": 1, "month": "2026-12", "allowance": 2000, "extra": 0, "used": 37,
     "units": {"small": 17, "large": 20, "recipe": 0}, "steps": {"small": 17, "large": 1, "recipe": 7},
     "updated": "2026-12-05T14:03:11Z"}

Nod Dot reads this file to show what's left. Only units and step counts are kept here: no tasks, no
model text, no keys.
"""
import json
import os
import time
from contextlib import contextmanager

from .. import config

try:
    import fcntl
except ImportError:                       # Windows
    fcntl = None

TIERS = ("small", "large", "recipe")


def path():
    return config.HOME / "usage.json"


def month(now=None):
    return time.strftime("%Y-%m", time.gmtime(now if now is not None else time.time()))


def _fresh(m, allowance):
    return {"v": 1, "month": m, "allowance": allowance, "extra": 0, "used": 0,
            "units": {t: 0 for t in TIERS}, "steps": {t: 0 for t in TIERS}, "updated": None}


class Usage:
    def __init__(self, allowance, file=None, clock=time.time):
        self.allowance = allowance
        self.file = file or path()
        self.clock = clock

    @contextmanager
    def _locked(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.file.with_name(".usage.lock"), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            if fcntl:
                fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def _load(self):
        m = month(self.clock())
        try:
            d = json.loads(self.file.read_text())
        except (OSError, ValueError):
            d = None
        if not isinstance(d, dict) or d.get("month") != m:
            d = _fresh(m, self.allowance)
        d["allowance"] = self.allowance           # agent.toml decides; the file shows what applied
        for k in ("units", "steps"):
            d.setdefault(k, {})
            for t in TIERS:
                d[k].setdefault(t, 0)
        d.setdefault("extra", 0)
        d.setdefault("used", 0)
        return d

    def _save(self, d):
        d["updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.clock()))
        tmp = self.file.with_name(f".usage.{os.getpid()}.tmp")
        with open(tmp, "w") as f:
            json.dump(d, f, indent=2)
        os.replace(tmp, self.file)

    def read(self) -> dict:
        with self._locked():
            return self._load()

    def left(self) -> float:
        d = self.read()
        return d["allowance"] + d["extra"] - d["used"]

    def can(self, units) -> bool:
        return units <= self.left()

    def charge(self, tier, units, steps=1) -> dict:
        with self._locked():
            d = self._load()
            d["used"] += units
            d["units"][tier] += units
            d["steps"][tier] += steps
            self._save(d)
            return d

    def grant(self, units) -> dict:
        """Extra units for this month only (after you said yes)."""
        with self._locked():
            d = self._load()
            d["extra"] += units
            self._save(d)
            return d


def text(d) -> str:
    """'37 of 2,000 units used in 2026-12 (1,963 left)'."""
    total = d["allowance"] + d.get("extra", 0)
    extra = f" ({d['allowance']:,g} plus {d['extra']:,g} you allowed)" if d.get("extra") else ""
    return f"{d['used']:,g} of {total:,g} units used in {d['month']}{extra}, {max(0, total - d['used']):,g} left"
