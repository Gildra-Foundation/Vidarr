"""Generate a disjoint supplement from all five captures, independent of buyouts."""

from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import levels as base

INITIAL = "439f2d4ea90be88e4a512c8e381ee124c3cc180dba57e2d247c9bf92e559f687"


def key(item, context, bonuses, mods):
    return item, context, tuple(bonuses), tuple(map(tuple, mods))


def variants(pins, existing):
    all_keys, regular = set(), set()
    totals = Counter()
    for name, (manifest, classes, _) in sorted(pins.items()):
        root = base.FIXTURES / name
        entries = json.loads(base.verified(root / "manifest.json", manifest))["files"]
        sources = [entry for entry in entries if entry["id"] is not None]
        catalog = json.loads(
            gzip.decompress(base.verified(root / "classes.json.gz", classes))
        )
        if catalog["versions"] != [row[0] for row in base.BUILDS[:2]] or catalog[
            "sources"
        ] != [source["sha256"] for source in sources]:
            raise ValueError(f"catalog mismatch {name}")
        for source in sources:
            realm = source["id"]
            raw = base.verified(root / f"{realm}.json.gz", source["sha256"], True)
            lots = json.loads(raw)["auctions"]
            if len(lots) != source["rows"]:
                raise ValueError(f"row count mismatch {name}/{realm}")
            counts = Counter()
            for lot in lots:
                counts["total"] += 1
                item = lot["item"]
                kinds = catalog["items"].get(str(item["id"]), [])
                if "pet_species_id" in item or not any(
                    k and k[0] in (2, 4) for k in kinds
                ):
                    continue
                identity = key(
                    item["id"],
                    item.get("context", 0),
                    item.get("bonus_lists", ()),
                    ((m["type"], m["value"]) for m in item.get("modifiers", ())),
                )
                all_keys.add(identity)
                # Price is used only to describe and reconcile the old subset.
                if lot.get("buyout") is None:
                    counts["bid_only"] += 1
                elif lot["buyout"] <= base.BUDGET:
                    regular.add(identity)
                    counts["priced"] += 1
                elif identity in existing:
                    counts["overlap"] += 1
                else:
                    counts["extra"] += 1
            print(name, realm, dict(counts))
            totals.update(counts)
    if regular != existing or len(all_keys) != 88981 or totals["total"] != 428022:
        raise ValueError("coverage drift")
    print("totals", dict(totals), "unique", len(all_keys), "original", len(existing))
    return sorted(all_keys - existing)


def generate(inputs):
    pinned = Path("captures.json").read_bytes()
    digest = sha256(pinned).hexdigest()
    pin, initial = json.loads(base.verified(Path("data/levels.json.gz"), INITIAL, True))
    existing = {key(*r[:4]) for r in initial}
    if pin != digest or len(initial) != len(existing) or len(existing) != 31781:
        raise ValueError("invalid original table")
    keys = variants(json.loads(pinned), existing)
    rows = []
    for item, _, bonuses, mods in keys:
        values = dict(mods)
        if len(values) != len(mods):
            raise ValueError(f"repeated modifier {item}")
        rows.append(
            dict(
                item=item,
                bonuses=bonuses,
                drop=values.get(9) or None,
                tuning=values.get(28) or None,
            )
        )
    columns = [base.replay(rows, inputs, *build) for build in base.BUILDS]
    records, counts, tables = [], Counter(), base.legacy_tables()
    for identity, row in zip(keys, rows, strict=True):
        levels = {row[c] for c in columns}
        candidate = None
        if len(levels) == 1:
            raw = levels.pop()
            if isinstance(raw, (int, float)) and raw > 0 and raw == int(raw):
                candidate = base.legacy(row, int(raw), tables)
                counts["confirmed"] += 1
                counts["legacy_correction"] += int(candidate != raw)
            else:
                counts["unknown"] += 1
        else:
            counts["disagreement"] += 1
        records.append([*identity, candidate])
    print("supplement", len(records), dict(counts))
    raw = json.dumps([digest, records], separators=(",", ":")).encode()
    packed = subprocess.check_output(["gzip", "-n", "-9"], input=raw)
    for label, blob in [("raw", raw), ("packed", packed)]:
        print(label, len(blob), sha256(blob).hexdigest())
    return packed


if __name__ == "__main__":
    with Path(sys.argv[2]).open("xb") as output:
        output.write(generate(Path(sys.argv[1])))
