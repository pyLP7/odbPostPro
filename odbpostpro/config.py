"""Load and validate the JSON configuration (no Abaqus imports here)."""
from __future__ import absolute_import, print_function

import io
import json
import os
import sys

# Config keyword -> (label used by the Abaqus/Viewer, constant used by the odb API)
INVARIANTS = {
    "mises": ("Mises", "MISES"),
    "magnitude": ("Magnitude", "MAGNITUDE"),
    "max_principal": ("Max. Principal", "MAX_PRINCIPAL"),
    "mid_principal": ("Mid. Principal", "MID_PRINCIPAL"),
    "min_principal": ("Min. Principal", "MIN_PRINCIPAL"),
    "tresca": ("Tresca", "TRESCA"),
    "pressure": ("Pressure", "PRESS"),
    "third_invariant": ("Third Invariant", "INV3"),
}
STANDARD_VIEWS = ("Front", "Back", "Top", "Bottom", "Left", "Right", "Iso")
REGION_TYPES = ("instance", "set", "section")
POSITIONS = ("NODAL", "INTEGRATION_POINT", "ELEMENT_NODAL", "CENTROID",
             "WHOLE_ELEMENT", "ELEMENT_FACE")
AXES = ("X", "Y", "Z")

DEFAULT_PLOTS = [
    {"name": "displacement", "variable": "U", "invariant": "magnitude"},
    {"name": "mises", "variable": "S", "invariant": "mises"},
]
DEFAULTS = {
    "title": None,
    "output_dir": "results",
    "steps": "all",
    "frames": "last",
    "views": ["Iso"],
    "regions": ["all"],
    "plots": DEFAULT_PLOTS,
    "image_size": [1600, 1000],
    "deformation_scale": "auto",
}


class ConfigError(ValueError):
    """The configuration file is not valid."""


def _native(value):
    """Turn Python 2 unicode into str: the Abaqus API rejects unicode."""
    if isinstance(value, dict):
        return dict((_native(k), _native(v)) for k, v in value.items())
    if isinstance(value, list):
        return [_native(v) for v in value]
    if sys.version_info[0] < 3 and not isinstance(value, (str, int, float, bool, type(None))):
        return value.encode("utf-8")
    return value


def _check(condition, message):
    if not condition:
        raise ConfigError(message)


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_index(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _check_keys(item, allowed, where):
    unknown = sorted(set(item) - set(allowed))
    _check(not unknown, "%s: unknown key(s) %s. Allowed: %s"
           % (where, ", ".join(map(str, unknown)), ", ".join(sorted(allowed))))


def _check_vector(value, where):
    _check(isinstance(value, list) and len(value) == 3 and all(map(_is_number, value))
           and any(value), "%s must be a non-zero list of three numbers" % where)


def _view(item):
    if isinstance(item, str):
        _check(item in STANDARD_VIEWS, "views: unknown view '%s'. Use one of %s or an object"
               % (item, ", ".join(STANDARD_VIEWS)))
        return {"name": item}
    _check(isinstance(item, dict) and item.get("name"), "views: each custom view needs a 'name'")
    where = "view '%s'" % item["name"]
    _check_keys(item, ("name", "direction", "up", "zoom"), where)
    if "direction" in item:
        _check_vector(item["direction"], where + ": direction")
        _check_vector(item.setdefault("up", [0, 1, 0]), where + ": up")
    else:
        _check(item["name"] in STANDARD_VIEWS, where + ": needs a 'direction'")
        _check("up" not in item, where + ": 'up' needs a 'direction'")
    if "zoom" in item:
        _check(_is_number(item["zoom"]) and item["zoom"] > 0, where + ": zoom must be positive")
    return item


def _region(item):
    if item == "all":
        return {"name": "all", "type": "all", "items": []}
    _check(isinstance(item, dict) and item.get("name"),
           "regions: use \"all\" or an object with name, type and items")
    where = "region '%s'" % item["name"]
    _check_keys(item, ("name", "type", "items"), where)
    _check(item.get("type") in REGION_TYPES,
           "%s: type must be one of %s" % (where, ", ".join(REGION_TYPES)))
    items = item.get("items")
    _check(isinstance(items, list) and items and all(isinstance(i, str) for i in items),
           where + ": items must be a non-empty list of names")
    return item


def _plot(item):
    _check(isinstance(item, dict) and item.get("name") and item.get("variable"),
           "plots: each plot needs a 'name' and a 'variable'")
    where = "plot '%s'" % item["name"]
    _check_keys(item, ("name", "variable", "invariant", "component", "position",
                       "min", "max", "cut", "isosurface"), where)
    _check(not ("invariant" in item and "component" in item),
           where + ": use either 'invariant' or 'component'")
    if "invariant" in item:
        _check(item["invariant"] in INVARIANTS, "%s: invariant must be one of %s"
               % (where, ", ".join(sorted(INVARIANTS))))
    if "position" in item:
        _check(item["position"] in POSITIONS,
               "%s: position must be one of %s" % (where, ", ".join(POSITIONS)))
    for key in ("min", "max", "isosurface"):
        if key in item:
            _check(_is_number(item[key]), "%s: %s must be a number" % (where, key))
    if "min" in item and "max" in item:
        _check(item["min"] < item["max"], where + ": min must be lower than max")
    _check(not ("cut" in item and "isosurface" in item),
           where + ": use either 'cut' or 'isosurface'")
    if "cut" in item:
        cut = item["cut"]
        _check(isinstance(cut, dict) and cut.get("axis") in AXES
               and _is_number(cut.get("position", 0)),
               where + ": cut must look like {\"axis\": \"X\", \"position\": 0.0}")
        _check_keys(cut, ("axis", "position"), where + ": cut")
        cut.setdefault("position", 0.0)
    return item


def _unique(items, what):
    # Names become file names, and Windows file names ignore case.
    from .naming import safe_name
    seen = {}
    for item in items:
        key = safe_name(item["name"]).lower()
        _check(key not in seen, "%s: '%s' and '%s' would give the same file name"
               % (what, seen.get(key), item["name"]))
        seen[key] = item["name"]


def normalise(raw, base_dir="."):
    """Validate a configuration dictionary and fill in the defaults."""
    _check(isinstance(raw, dict), "the configuration must be a JSON object")
    # A round trip through JSON gives a private copy to modify.
    raw = _native(json.loads(json.dumps(raw)))
    _check_keys(raw, list(DEFAULTS) + ["odb"], "configuration")
    _check(isinstance(raw.get("odb"), str) and raw["odb"], "'odb' (path of the .odb) is required")
    cfg = _native(json.loads(json.dumps(DEFAULTS)))
    cfg.update(raw)

    for key in ("odb", "output_dir"):
        _check(isinstance(cfg[key], str) and cfg[key], "'%s' must be a path" % key)
        cfg[key] = os.path.normpath(os.path.join(base_dir, cfg[key]))
    if not cfg["title"]:
        cfg["title"] = os.path.splitext(os.path.basename(cfg["odb"]))[0]

    steps = cfg["steps"]
    _check(steps == "all" or (isinstance(steps, list) and steps
                              and all(isinstance(s, str) for s in steps)),
           "steps must be \"all\" or a list of step names")
    frames = cfg["frames"]
    _check(frames in ("last", "all") or (isinstance(frames, list) and frames
                                         and all(map(_is_index, frames))),
           "frames must be \"last\", \"all\" or a list of frame indices")
    for key in ("views", "regions", "plots"):
        _check(isinstance(cfg[key], list) and cfg[key], "%s must be a non-empty list" % key)
    cfg["views"] = [_view(v) for v in cfg["views"]]
    cfg["regions"] = [_region(r) for r in cfg["regions"]]
    cfg["plots"] = [_plot(p) for p in cfg["plots"]]
    for key in ("views", "regions", "plots"):
        _unique(cfg[key], key)

    size = cfg["image_size"]
    _check(isinstance(size, list) and len(size) == 2 and all(map(_is_index, size))
           and min(size) >= 100, "image_size must be [width, height] in pixels, at least 100")
    scale = cfg["deformation_scale"]
    _check(scale == "auto" or (_is_number(scale) and scale >= 0),
           "deformation_scale must be \"auto\" or a number (0 draws the undeformed shape)")
    return cfg


def load(path):
    """Read a JSON file. Relative paths inside it start from its own folder."""
    with io.open(path, encoding="utf-8") as handle:
        try:
            raw = json.load(handle)
        except ValueError as error:
            raise ConfigError("%s is not valid JSON: %s" % (path, error))
    return normalise(raw, os.path.dirname(os.path.abspath(path)))
