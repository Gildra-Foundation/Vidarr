"""Generate typed, spec-bound static equipment. Reference totals are never read."""

import csv
import json
import math
from stock_items import FIELDS, SLOTS


def entries(path, manifest, profiles):
    with path.open() as f:
        if f.readline().strip() != f"# {manifest['revision']} {manifest['level']}":
            raise ValueError("Stale gear")
        reader = csv.DictReader(f, delimiter="\t")
        if reader.fieldnames[16 if profiles else 15 :] != FIELDS:
            raise ValueError("Wrong gear schema")
        for r in reader:
            name = r["profile"] if profiles else None
            spec = int(r["spec"])
            slot = SLOTS.index(r["slot"])
            if str(spec) not in manifest["specs"] or None in r:
                raise ValueError(("Invalid equipment", name, slot))
            values = [int(r[k]) for k in FIELDS]
            meta = {k: int(r[k]) for k in ("id", "level", "class", "subclass", "set")}
            if (
                f"id={meta['id']}" not in r["encoded"].split(",")
                or min(meta["level"], meta["id"]) <= 0
            ):
                raise ValueError("Wrong item")
            flags = {k: int(r[k]) for k in ("effects", "unique", "tuning_known")}
            if not set(flags.values()) <= {0, 1}:
                raise ValueError("Invalid flag")
            weapon = [float(r[k]) for k in ("min", "max", "speed", "dps")]
            if meta["class"] == 2:
                if (
                    not all(math.isfinite(x) and x > 0 for x in weapon)
                    or weapon[0] > weapon[1]
                ):
                    raise ValueError("Missing weapon data")
                payload = f"Some(stock::Weapon{{min:{weapon[0]},max:{weapon[1]},speed:{weapon[2]},dps:{weapon[3]}}})"
            elif any(weapon):
                raise ValueError("Unexpected weapon")
            else:
                payload = "None"
            fields = [f"{k}:{v}" for k, v in meta.items()] + [
                f"{k}:{str(bool(v)).lower()}" for k, v in flags.items()
            ]
            yield name, spec, slot, (
                f'stock::Item{{spec:{spec},slot:{slot},encoded:{json.dumps(r["encoded"])},weapon:{payload},stats:{values},'
                + ",".join(fields)
                + "},"
            )


def emit_items(path, manifest, line):
    groups = {}
    for name, spec, slot, row in entries(path, manifest, True):
        current, items = groups.setdefault(name, (spec, {}))
        if current != spec or slot in items:
            raise ValueError(("Inconsistent inventory", name, slot))
        items[slot] = row
    line("pub static STOCK_ALTERNATIVES:&[stock::Item]=&[")
    for _, _, _, row in entries(path.with_name("stock_necks.tsv"), manifest, False):
        line(row)
    line("];")
    line(f"pub static SLOT_NAMES:[&str;16]={json.dumps(SLOTS)};")
    line("pub static STOCK:&[stock::Profile]=&[")
    for name, (spec, items) in sorted(groups.items()):
        if not set(range(15)) <= items.keys():
            raise ValueError(("Missing gear", name))
        line(f"stock::Profile{{name:{json.dumps(name)},spec:{spec},items:&[")
        for _, item in sorted(items.items()):
            line(item)
        line("]},")
    line("];")
