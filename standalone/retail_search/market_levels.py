"""Compile the item level and weapon DBC cache separately from native validation samples."""

import argparse
import csv
from .market_metadata import COVERAGE, reconcile
from .hybrid_stats import actors
from pathlib import Path
import re
from .market_effects import digest
from .rounded_weapon import pages
from .market_weapons import load


def tables(source, out):
    def read(name):
        text = (source / "engine/dbc/generated" / (name + ".inc")).read_text()
        if "wow build 12.1.0.69587" not in text:
            raise ValueError("unexpected DBC build")
        return text

    def integers(text):
        for row in re.findall(r"^  \{([^{}]+)\}", text, re.M):
            yield list(map(int, row.split(",")))

    print("levels-v3 12.1.0.69587", file=out)
    curves = {92181}
    for line in read("item_data").splitlines():
        if line.startswith('  { "'):
            f = line.rsplit('"', 1)[1].split(",")
            item, base, required, inv, cls, curve = [
                int(f[i]) for i in (1, 5, 6, 10, 11, 27)
            ]
            modern = (
                cls == 4
                and inv == 12
                and not curve
                and (item, base, required)
                in {(245855, 220, 90), (265027, 100, 78), (274893, 100, 80)}
            )
            if curve:
                curves.add(curve)
            print(
                "i",
                item,
                base,
                curve,
                int(modern),
                required,
                int(f[9]),
                cls,
                int(f[12]),
                inv,
                file=out,
            )
    for k, _, _, _, cap, _ in integers(read("content_tuning")):
        print("t", k, max(0, cap), file=out)
    for _, k, t, a, b, c, d, _ in integers(read("item_bonus")):
        if t in (11, 13):
            curves.add(d)
        if t == 48:
            curves.add(a)
        print("b", k, t, a, b, c, d, file=out)
    points, rest = read("item_scaling").split("__item_scaling_config_data")
    configs, offsets = rest.split("__item_offset_curve_data")
    links = {i: (curve, offset) for i, curve, offset in integers(offsets)}
    for k, link, base, required, era in integers(configs):
        if link not in links:
            continue
        curve, offset = links[link]
        curves.add(curve)
        print("s", k, curve, offset, base, era, required, file=out)
    for line in points.splitlines():
        if line.startswith("  { "):
            k, _, x, y, *_ = line[4:].split(",")
            if int(k) in curves:
                print(
                    "p",
                    int(k),
                    x.strip().removesuffix("f"),
                    y.strip().removesuffix("f"),
                    file=out,
                )


def weapons(source, out):
    templates, budgets = load(source / "engine/dbc/generated")
    print("weapons-v1 12.1.0.69587", file=out)
    for ident, template in templates.items():
        print("w", ident, *template, file=out)
    for i in range(len(budgets[0])):
        for quality in range(7):
            print("d", *(table[i][quality] for table in budgets), file=out)


def samples(root, binary, out):
    build = digest(binary)
    expected = {
        f"{region}.{spec}.input.json"
        for region in ("eu-20261225-0622", "us-20261225-0018")
        for _, spec, *_ in actors()
    }
    if len(expected) != 80 or {p.name for p in root.glob("*.input.json")} != expected:
        raise ValueError("incomplete sample plans")
    for filename in sorted(expected):
        path = root / filename
        plan, results = pages(path, build)
        if (
            plan["characterLevel"] != 90
            or plan["spec"] != filename.split(".")[1]
            or not results
        ):
            raise ValueError("unexpected character level")
        for req in plan["variants"]:
            emit(out, path.name, req, *results[req["key"]])


def emit(out, name, req, row, status):
    ch = req["change"]
    mods = {m["type"]: m["value"] for m in ch["modifiers"]}
    if len(mods) != len(ch["modifiers"]) or mods.keys() - {
        9,
        28,
        29,
        30,
        64,
        *range(38, 52),
    }:
        raise ValueError("unknown modifiers")
    armor = -1
    if status == "native_resolved":
        stats = row["appliedStatsV1"]
        armor = stats[36]
        if (
            len(stats) != 46
            or type(armor) not in (int, float)
            or not 0 <= armor <= 4294967295
            or int(armor) != armor
        ):
            raise ValueError("invalid native armor")
    print(
        name,
        req["key"],
        status,
        row.get("itemLevel", 0),
        row.get("requiredLevel", 0),
        row.get("quality", 0),
        req["itemClassId"],
        req["itemSubclassId"],
        req["inventoryType"],
        int(armor),
        *[
            (row.get("weapon") or {}).get(k, "-")
            for k in ("minDamage", "maxDamage", "speedSeconds", "dps", "combatDps")
        ],
        ch["itemId"],
        mods.get(9, 0),
        mods.get(28, 0),
        int(bool(mods.keys() & {29, 30, 64})),
        *ch["bonusIds"],
        file=out,
    )


def market(root, binary, out, partial):
    def visitor(name, plan):
        return lambda req, row, status: emit(out, name, req, row, status)

    with COVERAGE.open() as f:
        reports = reconcile(root, digest(binary), csv.DictReader(f), partial, visitor)
    if len(reports) != 80:
        raise ValueError("incomplete market")
    print("pending", sum(r["variants"]["pending"] for r in reports))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    commands = p.add_subparsers(required=True)
    for fn, names in (
        (tables, ["source"]),
        (weapons, ["source"]),
        (samples, ["root", "binary"]),
        (market, ["root", "binary"]),
    ):
        cmd = commands.add_parser(fn.__name__)
        for arg in names + ["output"]:
            cmd.add_argument(arg, type=Path)
        if fn == market:
            cmd.add_argument("--partial", action="store_true")
        cmd.set_defaults(fn=fn)
    opts = vars(p.parse_args())
    output = opts.pop("output")
    tmp = output.with_suffix(".tmp")
    with tmp.open("w") as f:
        opts.pop("fn")(**opts, out=f)
    tmp.replace(output)
