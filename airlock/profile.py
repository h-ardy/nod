"""Screen profiles: where each control of an instrument program sits, read from profiles/<name>.yaml."""
from dataclasses import dataclass, field
from pathlib import Path

import yaml

PROFILES = Path(__file__).resolve().parent / "profiles"
KINDS = {"field", "dropdown", "button", "menu", "checkbox", "text", "dialog"}


@dataclass(frozen=True)
class Region:
    name: str
    screen: str
    kind: str
    box: tuple
    info: dict = field(default_factory=dict, compare=False)

    @property
    def center(self):
        return ((self.box[0] + self.box[2]) // 2, (self.box[1] + self.box[3]) // 2)

    def contains(self, x, y):
        return self.box[0] <= x < self.box[2] and self.box[1] <= y < self.box[3]


@dataclass
class Profile:
    app: str
    width: int
    height: int
    regions: dict          # screen -> {name: Region}
    keys: dict
    origin: tuple = (0, 0)  # where the window's top left sits on the captured screen

    @property
    def window_box(self):
        """The instrument window on the captured screen. Region boxes are relative to its top left."""
        return (self.origin[0], self.origin[1], self.origin[0] + self.width, self.origin[1] + self.height)

    def screen(self, name):
        return self.regions[name]

    def find(self, name):
        """The region with this name, on whichever screen it lives."""
        for regions in self.regions.values():
            if name in regions:
                return regions[name]
        raise KeyError(name)


def load(name="imagelab_sim", path=None) -> Profile:
    p = Path(path) if path else PROFILES / f"{name}.yaml"
    doc = yaml.safe_load(p.read_text())
    w, h = doc["window"]["width"], doc["window"]["height"]
    regions = {}
    for screen, items in doc["screens"].items():
        regions[screen] = {}
        for rname, spec in items.items():
            box = tuple(spec["box"])
            if spec.get("kind") not in KINDS:
                raise ValueError(f"{p.name}: {screen}.{rname} has unknown kind {spec.get('kind')!r}")
            if len(box) != 4 or not (0 <= box[0] < box[2] <= w and 0 <= box[1] < box[3] <= h):
                raise ValueError(f"{p.name}: {screen}.{rname} box {list(box)} is not inside the {w}x{h} window")
            info = {k: v for k, v in spec.items() if k not in ("kind", "box")}
            regions[screen][rname] = Region(rname, screen, spec["kind"], box, info)
    origin = (int(doc["window"].get("x", 0)), int(doc["window"].get("y", 0)))
    return Profile(doc["app"], w, h, regions, doc.get("keys") or {}, origin)
