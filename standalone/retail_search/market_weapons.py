"""Supply DBC weapon templates and level/quality budgets separately from the native oracle."""

import argparse
from collections import Counter
import csv
from hashlib import file_digest
import json
from pathlib import Path
import re
from .market_metadata import COVERAGE, reconcile
from .market_donors import load_raw

TABLES = ("one_hand", "one_hand_caster", "two_hand", "two_hand_caster")


def load(dbc):
    templates = {}
    with (dbc / "item_data.inc").open() as f:
        for line in f:
            if not line.startswith('  { "'):
                continue
            fields = line.rsplit('"', 1)[1].split(",")
            if int(fields[11]) != 2:
                continue
            ident = int(fields[1])
            if ident in templates:
                raise ValueError("duplicate item")
            templates[ident] = (
                int(fields[10]),
                int(fields[12]),
                int(fields[3], 16),
                int(fields[14]),
                fields[15].strip().removesuffix("f"),
            )
    text = (dbc / "item_weapon.inc").read_text()
    if "wow build 12.1.0.69587" not in text:
        raise ValueError("weapon build changed")
    budgets = []
    for name in TABLES:
        rows = []
        for i, line in enumerate(
            text.split(f"__item_damage_{name}_data {{ {{\n")[1]
            .split("} };")[0]
            .splitlines(),
            1,
        ):
            values = re.findall(r"([0-9]+\.[0-9]+)f", line)
            if len(values) != 7 or not re.match(r"\s*\{\s*" + str(i) + ",", line):
                raise ValueError("invalid weapon level")
            rows.append(values)
        if len(rows) != 1300:
            raise ValueError("incomplete weapon table")
        budgets.append(rows)
    return templates, budgets


def export(root, build, dbc, out, partial, blades=None, controls=None):
    templates, budgets = load(dbc)
    counts = {}

    def profile(name, plan):
        c = counts[name] = Counter()

        def visit(request, row, status):
            if status != "native_resolved" or row["itemClassId"] != 2:
                return
            c["weapons"] += 1
            ident = row["itemId"]
            if ident not in templates:
                c["unknown_template"] += 1
                return
            inventory, subclass, flags, delay, spread = templates[ident]
            if (inventory, subclass) != (row["inventoryType"], row["itemSubclassId"]):
                c["template_drift"] += 1
                return
            weapon = row.get("weapon")
            if not weapon:
                c["missing_native"] += 1
                return
            quality = row["quality"]
            if type(quality) != int or quality < 0:
                raise ValueError("invalid quality")
            if quality > 6:
                quality = 4
            bucket = [table[row["itemLevel"] - 1][quality] for table in budgets]
            print(
                name,
                request["key"],
                ident,
                inventory,
                subclass,
                flags,
                delay,
                spread,
                *bucket,
                *(weapon[k] for k in ("minDamage", "maxDamage", "speedSeconds", "dps")),
                *([weapon["combatDps"]] if blades else []),
                file=out,
            )
            c["projected"] += 1

        return visit

    if blades:

        def collect(name, req, row):
            if name not in counts:
                handlers[name] = profile(name, None)
            handlers[name](req, row, "native_resolved")
            return (row["itemLevel"], row["quality"], row.get("weapon"))

        handlers = {}
        coverage = Counter()
        cache = load_raw(
            blades,
            root,
            controls,
            build,
            partial,
            collect,
            weapons=True,
            coverage=coverage,
        )
        coverage["resolved_unique_including_controls"] = len(cache)
        return counts, coverage
    with COVERAGE.open() as f:
        rows = reconcile(root, build, csv.DictReader(f), partial, profile)
    if len(rows) != 80:
        raise ValueError("incomplete market")
    return counts, sum((r["variants"] for r in rows), Counter())


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("binary", type=Path)
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--partial", action="store_true")
    p.add_argument("--combat", nargs=2, type=Path, metavar=("BLADES", "CONTROLS"))
    args = p.parse_args()
    with args.binary.open("rb") as f:
        build = file_digest(f, "sha256").hexdigest()
    tmp = args.output.with_suffix(".tmp")
    with tmp.open("w") as out:
        counts, coverage = export(
            args.root,
            build,
            args.source / "engine/dbc/generated",
            out,
            args.partial,
            *(args.combat or ()),
        )
    tmp.replace(args.output)
    args.output.with_suffix(".json").write_text(
        json.dumps(
            dict(build=build, partial=args.partial, counts=counts, coverage=coverage),
            indent=2,
        )
        + "\n"
    )
    print(coverage, sum(counts.values(), Counter()))
