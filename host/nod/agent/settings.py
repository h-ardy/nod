"""The agent's settings: agent.toml next to this file, with ~/.nod/agent.toml on top."""
from pathlib import Path

try:
    import tomllib
except ImportError:                       # Python 3.10
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None

from .. import config

DEFAULTS = Path(__file__).with_name("agent.toml")
TIERS = ("small", "large")


class SettingsError(ValueError):
    pass


def user_path() -> Path:
    return config.HOME / "agent.toml"


def _read(path):
    if tomllib is None:
        raise SettingsError("reading agent.toml needs Python 3.11 or later (or pip install tomli)")
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise SettingsError(f"{path}: {e}") from None


def _merge(base, top):
    for k, v in top.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def load(extra=None) -> dict:
    """The settings, checked. extra (a dict) goes on top of everything, for tests."""
    cfg = _read(DEFAULTS)
    if user_path().exists():
        _merge(cfg, _read(user_path()))
    if extra:
        _merge(cfg, extra)
    for t in TIERS:
        m = cfg.get("models", {}).get(t)
        if not isinstance(m, dict) or not isinstance(m.get("id"), str) or not m["id"].strip():
            raise SettingsError(f"agent.toml: [models.{t}] needs an id")
        if not isinstance(m.get("units"), (int, float)) or m["units"] < 0:
            raise SettingsError(f"agent.toml: [models.{t}] units must be a number, 0 or more")
    for k in ("monthly_units", "extend_by"):
        if not isinstance(cfg["usage"].get(k), (int, float)) or cfg["usage"][k] < 0:
            raise SettingsError(f"agent.toml: [usage] {k} must be a number, 0 or more")
    if not isinstance(cfg["loop"].get("max_steps"), int) or cfg["loop"]["max_steps"] < 1:
        raise SettingsError("agent.toml: [loop] max_steps must be a whole number, 1 or more")
    return cfg


def units(cfg, tier) -> float:
    return cfg["recipe"]["units"] if tier == "recipe" else cfg["models"][tier]["units"]
