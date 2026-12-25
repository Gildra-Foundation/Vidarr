"""Generate compact Live legacy and type-51 trinket coefficients from DBC and M37 driver audits."""

import argparse
import csv
import gzip
import json
from pathlib import Path
import re
import subprocess
from collections import defaultdict

WEB = Path(__file__).resolve().parents[2] / "apps/web"
OUTPUT = WEB / "data/wow/auction-enhancements/trinket-budget.json"
REV = "18428cd3902412abc8ee274d19567d603e674e66"
TRACKS = {6654: 143, 6658: 146, 6660: 147, 13617: 125}


def templates():
    items = {}
    excluded = set()
    for snapshot in ("eu-20261225-0022", "us-20261225-0018"):
        root = WEB / "tests/auction/completion/fixtures" / snapshot
        refs = json.loads((root / "trinkets/trinket.references.json").read_bytes())
        files = json.loads(
            gzip.decompress((root / "trinket-tarot.json.gz").read_bytes())
        )["files"]
        for spec in (72, 251):
            effects = defaultdict(list)
            for row in files[f"trinkets-{spec}.effects.json"]["rows"]:
                if "itemId" in row:
                    effects[row["itemId"]].append(row)
            for ref in refs:
                offer = ref["offer"]
                item = offer["itemId"]
                if len(offer["bonusIds"]) != 1 or offer["bonusIds"][0] not in TRACKS:
                    continue
                rows = effects[item]
                if not rows or any(
                    not r["baseDriversOnly"]
                    or r["expected"] != r["found"]
                    or r["empty"] != (not r["found"])
                    or any(t not in ("equip", "use") for t, _ in r["found"])
                    for r in rows
                ):
                    excluded.add(item)
                    continue
                entry = (offer["bonusIds"][0], ref["itemLevel"], rows[0]["empty"])
                if items.setdefault(item, entry) != entry:
                    raise ValueError("conflicting templates")
    return {i: v for i, v in items.items() if i not in excluded}


def generate(source):
    def read(name):
        return subprocess.check_output(
            [
                "git",
                "-C",
                source,
                "show",
                REV + ":engine/dbc/generated/" + name + ".inc",
            ],
            text=True,
        )

    data = read("item_data")
    stats = data.splitlines()[1:]
    eligible = templates()
    hosts = {}
    for line in data.splitlines():
        if not line.startswith('  { "'):
            continue
        row = next(csv.reader([line[4:]], skipinitialspace=True))
        item = int(row[1])
        if item not in eligible or row[10:13] != ["12", "4", "0"]:
            continue
        track, preview, empty = eligible[item]
        alloc = {}
        if int(row[18]):
            start = int(row[17].split("[")[1][:-1])
            for s in stats[start : start + int(row[18])]:
                code, value, penalty = s.strip(" {},").split(",")
                if float(penalty.strip(" f")) or int(code) in alloc:
                    raise ValueError(s)
                alloc[int(code)] = int(value)
        hosts[item] = dict(
            base=int(row[5]),
            baseCurve=int(row[27]),
            track=track,
            preview=preview,
            empty=empty,
            required=int(row[6]),
            quality=int(row[9]),
            alloc=alloc,
        )
    scaling = read("item_scaling")
    curves, rest = scaling.split("__item_scaling_config_data")
    configs, offsets = rest.split("__item_offset_curve_data")

    def integers(text):
        for row in re.findall(r"^  \{([^{}]+)\}", text, re.M):
            yield list(map(int, row.split(",")))

    def curve_points(curve):
        points = [
            list(map(float, p))
            for p in re.findall(
                r"^  \{\s*%d,\s*\d+,\s*([\d.]+)f,\s*([\d.]+)f," % curve, curves, re.M
            )
        ]
        assert points and all(a[0] < b[0] for a, b in zip(points, points[1:]))
        return points

    config = {k: v for k, *v in integers(configs)}
    offset = {k: v for k, *v in integers(offsets)}
    tracks = {}
    bonuses = defaultdict(list)
    read_bonuses = read("item_bonus")
    for _, k, t, a, *args in integers(read_bonuses):
        bonuses[k].append((t, a, args[0]))
    for k, c in TRACKS.items():
        link, base, _, _ = config[c]
        curve, add = offset[link]
        assert base == 0 and [(t, a) for t, a, _ in bonuses[k] if t != 27] == (
            [(3, 3 if k == 6658 else 4)] if k in (6658, 6660) else []
        ) + [(51, c)]
        points = curve_points(curve)
        tracks[k] = dict(points=points, offset=add)
    # Type 13 reads value_4 and applies the Midnight squish after rounding.
    # These groups contain only a single scaling operation plus a label.
    legacy = {}
    for k in (1812, 3915, 3959, 3960, 4760):
        entries = [row for row in integers(read_bonuses) if row[1] == k]
        if [row[2] for row in entries] != [13, 12 if k == 1812 else 27]:
            raise ValueError(f"unverified legacy list {k}")
        legacy[k] = curve_points(entries[0][6])
    suffix = {}
    for k in (603, 604, 605, 607):
        [(t, stat, value)] = bonuses[k]
        assert t == 2
        suffix[k] = [stat, value]
    assert bonuses[6652] == [(0, 0, 0)]
    points = [0]
    for line in read("rand_prop_points").splitlines()[2:82]:
        values = [
            float(v.split(",")[1].strip(" f"))
            for v in re.findall(r"\{([^{}]+)\}", line)
        ]
        assert len(values) == 3 and len(set(values)) == 1
        points.append(values[0])

    def mult(section):
        vals = re.sub(r"//[^\n]*", "", section.split("{", 1)[1].split("}", 1)[0])
        return [0] + [float(v) for v in vals.split(",")[:80]]

    _, rating, stamina = read("sc_scale_data").split("// Trinket Multiplier")
    caps = [-1] * (max(row[0] for row in integers(read("content_tuning"))) + 1)
    inverted = []
    for k, _, _, minimum, cap, _ in integers(read("content_tuning")):
        if 0 < cap < minimum:
            inverted.append(k)
        caps[k] = max(0, cap)
    return dict(
        caps=caps,
        inverted=inverted,
        hosts=hosts,
        tracks=tracks,
        legacy=legacy,
        squish=curve_points(92181),
        suffix=suffix,
        points=points,
        rating=mult(rating),
        stamina=mult(stamina),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source")
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    output = (
        json.dumps(generate(args.source), sort_keys=True, separators=(",", ":")) + "\n"
    )
    if args.check:
        if OUTPUT.read_text() != output:
            raise SystemExit("trinket budget drift")
    else:
        OUTPUT.write_text(output)
