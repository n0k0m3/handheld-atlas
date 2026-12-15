#!/usr/bin/env python3
"""Validate device and SoC JSON files against the schemas.

Usage:
    uv run validate.py                 # every file under data/devices and data/socs
    uv run validate.py path/to/a.json  # one or more files
    uv run validate.py --no-outlines   # skip the outline checks (a new device has no outline yet)

Each device needs its three outline files (top, side, bottom). Each file must
parse, name its own device and view, and have the size of the device data, so
that the true-scale drawing and the printed numbers agree. After a size change
in a device file, run build_outlines.py.

Errors exit 1. A value outside its sanity range, a date that is not a real
date and a brand that does not match its folder are errors. A null field
without an unresolved entry is a warning only.
"""
import datetime
import json
import pathlib
import sys

from jsonschema import Draft202012Validator

sys.path.append(str(pathlib.Path(__file__).resolve().parent))

from outline_svg import VIEWS, parse_svg  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCHEMA_DIR = ROOT / "schema"
DEV_DIR = ROOT / "data" / "devices"
SOC_DIR = ROOT / "data" / "socs"
OUT_DIR = ROOT / "outlines"

# An outline and the device data may differ by this much, in mm.
OUTLINE_TOL_MM = 0.1

# (low, high) inclusive. These are sanity limits, wider than any handheld in the
# data, so a value outside is a typing error (6370 for 637 g, a sign, a unit).
# Outside the range is an error. Widen a limit when a real device needs it.
RANGES = {
    "msrp_usd": (100, 10000),
    "weight_g.handheld.stated": (300, 2000),
    "weight_g.handheld.measured": (300, 2000),
    "dims_mm.handheld.w": (150, 420),
    "dims_mm.handheld.h": (70, 220),
    "dims_mm.handheld.d": (8, 70),
    "dims_mm.handheld.d_max": (15, 80),
    "screen.size_in": (4.5, 13),
    "screen.res_w": (640, 5120),
    "screen.res_h": (480, 3200),
    "screen.refresh_hz": (30, 360),
    "screen.nits_peak": (100, 5000),
    "screen.nits_sdr": (100, 5000),
    "battery.wh": (15, 200),
    "battery.charge_w": (10, 400),
    "ram.speed_mts": (1600, 12000),
}
DATE_FIELDS = ("announce_date", "release_date")
DATE_RANGE = (datetime.date(2015, 1, 1), datetime.date(2035, 12, 31))

# The site serves /home, /browse, /compare and /index as screens before it
# looks up a device id, so a device with one of these ids could never open its
# sheet. The pages build also writes index.html and 200.html, and a device page
# <id>.html with one of those names would overwrite them.
RESERVED_IDS = {"home", "browse", "compare", "index", "200"}

# Every device needs a source entry for each of these groups,
# or one "*" source (the official spec page) that covers all of them.
SOURCE_GROUPS = ["dims_mm", "weight_g", "soc_id", "storage", "ports", "screen", "battery", "controls"]


def load_schema(name):
    with open(SCHEMA_DIR / name) as f:
        return Draft202012Validator(json.load(f))


def get_path(obj, dotted):
    cur = obj
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def null_leaves(obj, prefix=""):
    """Yield dot paths of every null leaf."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from null_leaves(v, f"{prefix}{k}.")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from null_leaves(v, f"{prefix}{i}.")
    elif obj is None:
        yield prefix.rstrip(".")


def outline_sizes(data, view, kind):
    """Return the (w, h) pairs in mm that an outline of this view may have.

    They mirror build_outlines.py and box_outline.py: top and bottom use the
    handheld footprint (a traced clamshell top may use dims_mm.closed), a box
    side is h x d, and a traced side is h x d_max when the data has one.
    """
    dims = data.get("dims_mm") or {}
    hand = dims.get("handheld") or {}
    if view == "side":
        sizes = [(hand.get("h"), hand.get("d"))]
        if kind == "traced" and hand.get("d_max") is not None:
            sizes = [(hand.get("h"), hand["d_max"])]
        return sizes
    sizes = [(hand.get("w"), hand.get("h"))]
    if kind == "traced" and view == "top" and dims.get("closed"):
        sizes.append((dims["closed"].get("w"), dims["closed"].get("h")))
    return sizes


def check_outlines(path, data, errors):
    slug = data.get("id")
    for view in VIEWS:
        f = OUT_DIR / f"{slug}.{view}.svg"
        rel = f.relative_to(ROOT)
        if not f.exists():
            errors.append(f"{path}: missing {rel}; run build_outlines.py --slugs {slug}")
            continue
        try:
            o = parse_svg(f)
        except (OSError, ValueError) as e:
            # parse_svg starts its message with the full path.
            errors.append(f"{rel}: {str(e).split(': ', 1)[-1]}")
            continue
        if o["slug"] != slug or o["view"] != view:
            errors.append(f"{rel}: data-device/data-view say {o['slug']}/{o['view']}, not {slug}/{view}")
        if o["kind"] not in ("traced", "box"):
            errors.append(f"{rel}: data-kind is {o['kind']!r}, not traced or box")
        sizes = [s for s in outline_sizes(data, view, o["kind"]) if all(isinstance(x, (int, float)) for x in s)]
        if sizes and not any(abs(o["w"] - w) <= OUTLINE_TOL_MM and abs(o["h"] - h) <= OUTLINE_TOL_MM for w, h in sizes):
            want = " or ".join(f"{w:g} x {h:g}" for w, h in sizes)
            errors.append(f"{rel}: outline is {o['w']:g} x {o['h']:g} mm but the device data gives {want};"
                          f" run build_outlines.py --slugs {slug}")


def check_device(path, data, soc_ids, want_outlines, errors, warns):
    if data.get("id") != path.stem:
        errors.append(f"{path}: id '{data.get('id')}' does not match file name '{path.stem}'")
    if data.get("id") in RESERVED_IDS:
        errors.append(f"{path}: id '{data.get('id')}' is a site screen name ({', '.join(sorted(RESERVED_IDS))}); pick another id")
    if data.get("soc_id") not in soc_ids:
        errors.append(f"{path}: soc_id '{data.get('soc_id')}' has no file in data/socs/")

    fields = {s.get("field") for s in data.get("sources", [])}
    if "*" not in fields:
        for g in SOURCE_GROUPS:
            if not any(f == g or f.startswith(g + ".") for f in fields):
                errors.append(f"{path}: no source for '{g}' (add a '*' source or one per group)")

    for dotted, (lo, hi) in RANGES.items():
        v = get_path(data, dotted)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and not (lo <= v <= hi):
            errors.append(f"{path}: {dotted}={v} is outside {lo}-{hi}; fix the value, or widen RANGES for a real device")

    # The schema pattern accepts any digits. A date (YYYY, YYYY-MM or YYYY-MM-DD) must be a real one.
    for key in DATE_FIELDS:
        v = data.get(key)
        if isinstance(v, str):
            try:
                day = datetime.date.fromisoformat(v + "-01-01"[len(v) - 4:] if len(v) in (4, 7) else v)
            except ValueError:
                errors.append(f"{path}: {key}={v!r} is not a real date (YYYY, YYYY-MM or YYYY-MM-DD)")
                continue
            if not (DATE_RANGE[0] <= day <= DATE_RANGE[1]):
                errors.append(f"{path}: {key}={v} is outside {DATE_RANGE[0]} to {DATE_RANGE[1]}")

    # One spelling per brand: the brand in lower-case letters and digits is the folder name.
    brand = data.get("brand")
    if isinstance(brand, str):
        if brand != brand.strip() or "  " in brand:
            errors.append(f"{path}: brand {brand!r} has extra spaces")
        folded = "".join(ch for ch in brand.lower() if ch.isalnum())
        if path.resolve().parent.parent == DEV_DIR and folded != path.parent.name:
            errors.append(f"{path}: brand {brand!r} does not match its folder '{path.parent.name}'")

    # Thickness: d is the figure of the source, d_point says where it was measured.
    hh = get_path(data, "dims_mm.handheld") or {}
    point, dmax = hh.get("d_point"), hh.get("d_max")
    if point is None:
        errors.append(f"{path}: dims_mm.handheld.d_point is missing (body, thickest or unknown)")
    elif dmax is not None and point != "body":
        errors.append(f"{path}: dims_mm.handheld.d_point must be 'body' when d_max is set")
    if dmax is not None and isinstance(hh.get("d"), (int, float)) and dmax <= hh["d"]:
        errors.append(f"{path}: dims_mm.handheld.d_max={dmax} must be larger than d={hh['d']}")

    # The price belongs to one configuration. It must be a configuration of this row.
    cfg = data.get("msrp_config") or {}
    for key, dotted in (("ram_gb", "ram.sizes_gb"), ("storage_gb", "storage.capacities_gb")):
        v, options = cfg.get(key), get_path(data, dotted) or []
        if v is not None and v not in options:
            errors.append(f"{path}: msrp_config.{key}={v} is not in {dotted} {options}")

    unresolved = {u["field"] for u in data.get("unresolved", [])}
    undocumented = [
        p for p in null_leaves(data)
        if not any(p == u or p.startswith(u + ".") or u.startswith(p) for u in unresolved)
        and not p.split(".")[-1] in {"note", "notes", "variant", "stick_note", "measured_source", "mapping_note", "process_note"}
    ]
    if undocumented:
        warns.append(f"{path}: {len(undocumented)} null field(s) without an unresolved entry: {', '.join(undocumented[:6])}{' ...' if len(undocumented) > 6 else ''}")

    if want_outlines:
        check_outlines(path, data, errors)


def check_soc(path, data, errors, warns):
    if data.get("id") != path.stem:
        errors.append(f"{path}: id '{data.get('id')}' does not match file name '{path.stem}'")
    pm = data.get("passmark", {})
    if pm.get("cpu_mark") is None:
        warns.append(f"{path}: passmark.cpu_mark is null")
    if pm.get("g3d_mark") is None:
        warns.append(f"{path}: passmark.g3d_mark is null")


def main(argv):
    # --outlines was the old opt-in flag. The checks are now the default, and the flag is still accepted.
    want_outlines = "--no-outlines" not in argv
    files = [pathlib.Path(a) for a in argv if not a.startswith("--")]
    if not files:
        files = sorted(DEV_DIR.rglob("*.json")) + sorted(SOC_DIR.glob("*.json"))

    dev_schema = load_schema("device.schema.json")
    soc_schema = load_schema("soc.schema.json")
    soc_ids = {p.stem for p in SOC_DIR.glob("*.json")}

    errors, warns = [], []
    n_dev = n_soc = 0
    for path in files:
        try:
            with open(path) as f:
                data = json.load(f)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{path}: cannot parse JSON: {e}")
            continue
        is_soc = SOC_DIR in path.resolve().parents
        schema = soc_schema if is_soc else dev_schema
        for err in sorted(schema.iter_errors(data), key=lambda e: list(e.path)):
            loc = "/".join(str(p) for p in err.path) or "<root>"
            errors.append(f"{path}: schema: {loc}: {err.message[:160]}")
        if is_soc:
            n_soc += 1
            check_soc(path, data, errors, warns)
        else:
            n_dev += 1
            check_device(path, data, soc_ids, want_outlines, errors, warns)

    for w in warns:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")
    print(f"\n{n_dev} device file(s), {n_soc} SoC file(s): {len(errors)} error(s), {len(warns)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
