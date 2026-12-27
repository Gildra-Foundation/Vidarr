"""Static combat rating conversions and DR curves for the pinned Live level."""

import json
from pathlib import Path
import re
import sys
from source import BUILD, LEVEL, REVISION

LABELS = {
    "CRIT": "Crit - Melee",
    "HASTE": "Haste - Melee",
    "MASTERY": "Mastery",
    "DAMAGE_VERS": "Versatility - Damage Done",
    "HEAL_VERS": "Versatility - Healing Done",
    "MITIGATION_VERS": "Versatility - Damage Taken",
    "LEECH": "Lifesteal",
    "SPEED": "Speed",
    "AVOIDANCE": "Avoidance",
}
CURVES = {"SECONDARY": 21024, "TERTIARY": 21025, "MITIGATION": 21035}


def attributes(dbc, level=LEVEL):
    # SimC keeps the base attributes outside the generated DBC directory.
    src = (dbc.parent / "sc_extra_data.inc").read_text()
    classes = src.split("__gt_class_stats_by_level[][120] =", 1)[1].split("};", 1)[0]
    groups = re.split(r"^  \{ // ", classes, flags=re.M)[1:]

    def rows(group):
        return [
            list(map(int, row.split(",")))
            for row in re.findall(r"^ +\{([0-9, -]+)\s*\}", group, re.M)
        ]

    base = []
    if len(groups) != 14:
        raise ValueError("Class count changed")
    for group in groups:
        values = rows(group)
        if len(values) != 120 or len(values[level - 1]) != 5:
            raise ValueError(group.splitlines()[0])
        base.append(values[level - 1][:4])
    races = src.split("__gt_race_stats[] =", 1)[1].split("};", 1)[0]
    offsets = rows(races)
    if len(offsets) != 33 or any(len(row) != 5 for row in offsets):
        raise ValueError("Race table changed")
    return dict(classes=base, races=[row[:4] for row in offsets])


def snapshot(dbc, level=LEVEL):
    if not 1 <= level <= LEVEL:
        raise ValueError("Unsupported rating level")

    def read(name):
        text = (dbc / name).read_text()
        if BUILD not in text.splitlines()[0]:
            raise ValueError(f"Unexpected Live build in {name}")
        return text

    scale = (
        read("sc_scale_data.inc")
        .split(f"__combat_ratings[][{LEVEL}] = {{", 1)[1]
        .split("};", 1)[0]
    )
    rows = {}
    for name, block in re.findall(r"  // ([^\n]+)\n  \{([^}]+)\}", scale):
        vals = [
            float(s) for s in re.sub(r"//[^\n]*", "", block).replace(",", " ").split()
        ]
        if name in rows or len(vals) != LEVEL or vals[level - 1] <= 0:
            raise ValueError(name)
        rows[name] = vals[level - 1]
    for label in ("Crit", "Haste"):
        if (
            len({rows[f"{label} - {kind}"] for kind in ("Melee", "Ranged", "Spell")})
            != 1
        ):
            raise ValueError(f"Rating differs by attack type: {label}")
    curves = {}
    scaling = read("item_scaling.inc")
    for name, key in CURVES.items():
        points = []
        for i, x, y in re.findall(
            r"^  \{ " + str(key) + r",\s*(\d+),\s*([\d.]+)f,\s*([\d.]+)f,",
            scaling,
            re.M,
        ):
            if int(i) != len(points) or (points and float(x) <= points[-1][0]):
                raise ValueError(key)
            points.append([float(x), float(y)])
        if len(points) < 2 or points[0] != [0.0, 0.0]:
            raise ValueError(key)
        curves[name] = points
    # Effect 11597 of The Human Spirit, aura 405. Guard which ratings it modifies.
    spirit = re.search(
        r"^  \{\s+11597,\s+20598,\s+0,\s+6,\s+405,.*", read("sc_spell_data.inc"), re.M
    )
    fields = spirit[0].split(",")
    if int(fields[16]) != 1913521920:
        raise ValueError("Human rating mask changed")
    return dict(
        build=BUILD,
        revision=REVISION,
        level=level,
        per_point={k: rows[v] for k, v in LABELS.items()},
        curves=curves,
        human_percent=float(fields[15]),
        attributes=attributes(dbc, level),
    )


def write_ratings(dbc, output):
    (output / "ratings.json").write_text(
        json.dumps(snapshot(dbc), indent=2, allow_nan=False) + "\n"
    )


def emit_ratings(data, manifest, line):
    if any(data[k] != manifest[k] for k in ("revision", "level", "build")):
        raise ValueError("Mixed rating and spell snapshots")
    for key, count in (("classes", 14), ("races", 33)):
        rows = data["attributes"][key]
        line(f"const BASE_{key.upper()}:[[i32;4];{count}]={rows};")
    for name in LABELS:
        line(f"const {name}:f64={data['per_point'][name]};")
    line(f"const HUMAN_PERCENT:f64={data['human_percent']};")
    for name in CURVES:
        line(f"const {name}:&[(f64,f64)]=&{[tuple(v) for v in data['curves'][name]]};")


if __name__ == "__main__":
    write_ratings(Path(sys.argv[1]) / "engine/dbc/generated", Path("data"))
