"""Generate offline item allocations and export separate per-actor comparison rows."""

import argparse
import csv
import json
from pathlib import Path
import re
from .hybrid_stats import actors
from .market_effects import digest
from .market_metadata import COVERAGE, reconcile
from .market_stats import vector
from .rounded_weapon import pages


def tables(source, out):
    def read(name):
        text = (source / "engine/dbc/generated" / (name + ".inc")).read_text()
        if "wow build 12.1.0.69587" not in text:
            raise ValueError("unexpected DBC build")
        return text

    print("allocations-v1 12.1.0.69587", file=out)
    data = read("item_data").splitlines()
    count = int(re.search(r"__item_stats_data\[(\d+)\]", data[0])[1])
    for line in data[1 : count + 1]:
        code, alloc, mul = line.strip(" {},").split(",")
        print("a", int(code), int(alloc), mul.strip(" f"), file=out)
    for line in data[count + 1 :]:
        if not line.startswith('  { "'):
            continue
        row = line.rsplit('"', 1)[1].split(",")
        size = int(row[18])
        index = int(row[17].split("[")[1][:-1]) if size else 0
        if not 0 <= index <= index + size <= count or size > 10:
            raise ValueError("invalid stat range")
        print("i", int(row[1]), index, size, int(row[25]), file=out)

    def column(text, size=1300):
        values = re.sub(r"//[^\n]*", "", text.split("{", 1)[1].split("}", 1)[0])
        values = [x.strip() for x in values.split(",") if x.strip()]
        if len(values) != size:
            raise ValueError("invalid multiplier length")
        return values + ["0"] * (1300 - size)

    scale = read("sc_scale_data")
    costs = column(scale.split("__item_socket_cost_per_level")[1], 1000)
    multipliers = []
    for section in ("__combat_ratings_mult_by_ilvl", "__stamina_mult_by_ilvl"):
        data = scale.split(section)[1]
        multipliers.extend(
            column(data.split("// " + name + " Multiplier")[1])
            for name in ("Armor", "Weapon", "Trinket", "Jewelry")
        )
    for i, line in enumerate(read("rand_prop_points").splitlines()[2:1302]):
        values = [
            v.strip(" f")
            for block in re.findall(r"\{([^{}]+)\}", line)
            for v in block.split(",")
        ]
        if len(values) != 15 or int(line.split(",")[0].strip(" {")) != i + 1:
            raise ValueError("invalid points")
        print("p", *values, *(col[i] for col in multipliers), costs[i], file=out)


def emit(out, name, spec, req, row=None, status=None):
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
    values = vector(row) if status == "native_resolved" else ()
    print(
        spec,
        name,
        req["key"],
        *([status, row.get("itemLevel", 0)] if status else []),
        ch["itemId"],
        *(mods.get(i, 0) for i in (9, 28, 29, 30, 64)),
        len(ch["bonusIds"]),
        *ch["bonusIds"],
        *values,
        file=out
    )


def requests(root, out):
    """Use only the original market plans. No binary or report pages are opened."""
    specs = {slug: i for i, slug, *_ in actors()}
    for region in ("eu-20261225-0622", "us-20261225-0018"):
        for slug, spec in sorted(specs.items()):
            name = region + "." + slug
            plan = json.loads((root / (name + ".input.json")).read_bytes())
            if (
                plan["characterLevel"] != 90
                or plan["spec"] != slug
                or not plan["variants"]
            ):
                raise ValueError("unexpected plan")
            seen = set()
            for req in plan["variants"]:
                if req["key"] in seen:
                    raise ValueError("duplicate variant")
                seen.add(req["key"])
                emit(out, name, spec, req)


def samples(root, binary, out):
    build = digest(binary)
    for region in ("eu-20261225-0622", "us-20261225-0018"):
        for spec, slug, *_ in actors():
            name = region + "." + slug
            plan, results = pages(root / (name + ".input.json"), build)
            if plan["characterLevel"] != 90 or plan["spec"] != slug or not results:
                raise ValueError("unexpected sample")
            for req in plan["variants"]:
                emit(out, name, spec, req, *results[req["key"]])


def market(root, binary, out, partial):
    specs = {slug: i for i, slug, *_ in actors()}

    def visitor(name, plan):
        spec = specs[plan["spec"]]
        return lambda req, row, status: emit(out, name, spec, req, row, status)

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
        (requests, ["root"]),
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
