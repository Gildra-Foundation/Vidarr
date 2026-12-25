"""Find market set memberships for which the pinned SimC cannot verify a bonus."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from .market_gear import BUILD


def catalog(source):
    raw = (source / "engine/dbc/generated/item_set_bonus.inc").read_text()
    if "wow build " + BUILD not in raw:
        raise ValueError("unexpected client build")
    result = Counter()
    for line in raw.splitlines():
        if line.startswith('  { "'):
            fields = line.rsplit('"', 1)[1].split(",")
            result[int(fields[2])] += 1
    if len(result) != 151 or result.total() != 1183:
        raise ValueError("unexpected set bonus catalog")
    return result


def summarize(offers):
    # Keep realms and actors separate. Several variants of a single item
    # cannot count twice toward a SimC threshold.
    items = defaultdict(set)
    keys = set()
    lots = 0
    for name, key, item, realm, count in offers:
        items[name, realm].add(item)
        keys.add((name, key))
        lots += count
    sizes = [len(v) for v in items.values()]
    return len(keys), lots, len(items), max(sizes), sum(n >= 2 for n in sizes)


def report(source, root, reference, output):
    catalog_counts = catalog(source)
    sets = defaultdict(list)
    current = None
    with reference.open() as f:
        for line in f:
            name, key, item, status, *fields = line.split()
            if name != current:
                if current is not None and pending:
                    raise ValueError("incomplete actor")
                current = name
                plan = json.loads((root / (name + ".input.json")).read_bytes())
                pending = {v["key"]: v for v in plan["variants"]}
            v = pending.pop(key)
            if int(item) != v["change"]["itemId"]:
                raise ValueError("item mismatch")
            if status == "native_resolved" and int(fields[1]):
                for realm, count in v["lots"]:
                    sets[int(fields[1])].append((name, key, int(item), realm, count))
    if not current or pending:
        raise ValueError("incomplete source")
    rows = [
        [key, catalog_counts[key], *summarize(group)]
        for key, group in sorted(sets.items())
    ]
    if sum(r[2] for r in rows) != 8227:
        raise ValueError("incomplete set rows")
    with output.open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            "set_id simc_records variants lots actor_realms max_distinct_items actor_realms_with_multiple_items".split()
        )
        writer.writerows(rows)
    print(
        len(rows),
        sum(r[1] > 0 for r in rows),
        sum(r[5] >= 2 for r in rows),
        sum(r[3] for r in rows),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("source", "root", "reference", "output"):
        p.add_argument(key, type=Path)
    report(**vars(p.parse_args()))
