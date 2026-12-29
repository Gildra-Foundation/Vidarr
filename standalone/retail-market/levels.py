"""Generate offline item-level checks from realm auctions, LibBonusId and curve 92181."""

import argparse
import gzip
import json
import subprocess
import sys
from collections import Counter
from hashlib import sha256
from math import floor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from standalone.retail_search.market_drop_check import BUILDS, FIXTURES, replay

BUDGET = 12_500_000


def verified(path, digest, compressed=False):
    data = path.read_bytes()
    if compressed:
        data = gzip.decompress(data)
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"source mismatch for {path}")
    return data


def variants(pins):
    seen = set()
    for name, (manifest, classes, _) in sorted(pins.items()):
        root = FIXTURES / name
        entries = json.loads(verified(root / "manifest.json", manifest))["files"]
        sources = [entry for entry in entries if entry["id"] is not None]
        catalog = json.loads(
            gzip.decompress(verified(root / "classes.json.gz", classes))
        )
        versions = [row[0] for row in BUILDS[:2]]
        digests = [s["sha256"] for s in sources]
        if catalog["versions"] != versions or catalog["sources"] != digests:
            raise ValueError(f"catalog mismatch for {name}")
        for source in sources:
            realm = source["id"]
            auctions = json.loads(
                verified(root / f"{realm}.json.gz", source["sha256"], True)
            )["auctions"]
            if len(auctions) != source["rows"]:
                raise ValueError(f"row count mismatch for {name} {realm}")
            count = 0
            for lot in auctions:
                item = lot["item"]
                if "pet_species_id" in item or not 0 < lot.get("buyout", 0) <= BUDGET:
                    continue
                kinds = catalog["items"][str(item["id"])]
                if not any(k and k[0] in (2, 4) for k in kinds):
                    continue
                bonuses = tuple(item.get("bonus_lists", ()))
                mods = tuple((m["type"], m["value"]) for m in item.get("modifiers", ()))
                seen.add((item["id"], item.get("context", 0), bonuses, mods))
                count += 1
            print(name, realm, len(auctions), count, len(seen))
    return sorted(seen)


def legacy_tables():
    digest = "628fdaf71f827f141767a1c7dea220cce225b0cbbff975891a138caa4adb99e0"
    raw = verified(HERE / "data/levels3.db.gz", digest, True)
    bonuses, configs, points = {}, {}, []
    for line in raw.decode().splitlines():
        match line.split():
            case ["b", ident, "49", config, *_]:
                bonuses.setdefault(int(ident), set()).add(int(config))
            case ["s", config, _, offset, base, era, _]:
                configs[int(config)] = (int(offset), int(base), int(era))
            case ["p", "92181", x, y]:
                points.append((float(x), float(y)))
    return bonuses, configs, points


def legacy(row, level, tables):
    """Only for a unanimous pre-squish level from all three builds."""
    if row["drop"] is not None or level <= 266:
        return level
    bonuses, configs, points = tables
    matches = {c for b in row["bonuses"] for c in bonuses.get(b, ())}
    if len(matches) != 1:
        return level
    offset, raw, era = configs[matches.pop()]
    if offset != 0 or era >= 2 or raw != level:
        return level
    for (a, b), (c, d) in zip(points, points[1:]):
        if a <= raw <= c:
            return floor(b + (raw - a) * (d - b) / (c - a) + 0.5)
    raise ValueError(f"unverified point on 92181: {raw}")


def main(inputs, output):
    pins = (HERE / "captures.json").read_bytes()
    keys = variants(json.loads(pins))
    if not keys:
        raise ValueError("no auction variants found")
    rows = []
    for item, _, bonuses, mods in keys:
        values = dict(mods)
        if len(values) != len(mods):
            raise ValueError(f"duplicate modifier on {item}")
        rows.append(
            dict(
                item=item,
                bonuses=bonuses,
                drop=values.get(9) or None,
                tuning=values.get(28) or None,
            )
        )
    columns = [replay(rows, inputs, *build) for build in BUILDS]
    records = []
    counts = Counter()
    for key, row in zip(keys, rows, strict=True):
        levels = {row[c] for c in columns}
        level = None
        if len(levels) != 1:
            counts["disagreement"] += 1
            print("disagreement", key, [row[c] for c in columns])
        else:
            value = levels.pop()
            if isinstance(value, (float, int)) and value > 0 and value == int(value):
                level = int(value)
                counts["confirmed"] += 1
            else:
                counts["unknown"] += 1
        records.append([*key, level])

    def encode():
        return json.dumps(
            [sha256(pins).hexdigest(), records], separators=(",", ":")
        ).encode()

    print("before_92181", sha256(encode()).hexdigest())
    tables = legacy_tables()
    changes = Counter()
    for record, row in zip(records, rows, strict=True):
        if record[-1] is not None:
            old = record[-1]
            record[-1] = legacy(row, old, tables)
            if old != record[-1]:
                changes[(old, record[-1])] += 1
    print("curve_92181", dict(sorted(changes.items())))
    raw = encode()
    packed = subprocess.check_output(["gzip", "-n", "-9"], input=raw)
    output.write_bytes(packed)
    print("variants", len(keys), dict(counts))
    print("json", len(raw), sha256(raw).hexdigest())
    print("gzip", len(packed), sha256(packed).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("output", type=Path)
    main(**vars(parser.parse_args()))
