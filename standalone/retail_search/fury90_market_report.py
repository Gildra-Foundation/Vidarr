"""Write the pinned full-intake counts and a non-ranking joint receipt per realm."""

from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

ELIGIBLE = "9bb92664c1b3f2dbd4b3b75b6921f5d5798be26edc878b59b949887789dd16c6"


def sample(row):
    """Exercise three simultaneous replacements and the four-piece threshold."""
    parts = []
    for slot in ("NECK", "HEAD", "CHEST"):
        price, auction, key = min(
            (p, a, c["key"])
            for c in row["candidates"]
            if slot in c["slots"]
            for a, p, _ in c["lots"]
        )
        parts.append([slot, key, auction, price])
    return dict(
        snapshot=row["snapshot"],
        realm=row["realm"],
        parts=parts,
        cost=sum(p[-1] for p in parts),
    )


def report(folder):
    raw = (folder / "eligible.jsonl").read_bytes()
    if sha256(raw).hexdigest() != ELIGIBLE:
        raise ValueError("unexpected physical market")
    markets = list(map(json.loads, raw.splitlines()))
    checks = list(
        map(json.loads, (folder / "coverage.jsonl").read_bytes().splitlines())
    )
    keys = sorted(set().union(*(row["counts"].keys() for row in markets)))
    columns = [
        "snapshot",
        "realm",
        "total",
        *keys,
        "slots",
        "keys",
        "checks",
        "placements",
        "m69",
        "matchedOrder",
        "effects",
        "weaponGap",
        "higher",
        "max",
    ]
    totals = Counter()
    with (folder / "orders.jsonl").open("w") as orders, (folder / "market.csv").open(
        "w", newline=""
    ) as out:
        writer = csv.DictWriter(out, fieldnames=columns, restval=0, lineterminator="\n")
        writer.writeheader()
        for row, verified in zip(markets, checks, strict=True):
            candidates = row["candidates"]
            fields = {
                "snapshot": row["snapshot"],
                "realm": row["realm"],
                "total": row["total"],
                **row["counts"],
            }
            fields.update(
                slots=len({s for c in candidates for s in c["slots"]}),
                keys=len(candidates),
                checks=sum(len(c["slots"]) for c in candidates),
                higher=sum(
                    len(c["lots"])
                    for c in candidates
                    if any(
                        c["level"] > v["level"]
                        for v in row["base"]
                        if v["slotType"] in c["slots"]
                    )
                ),
                max=max(c["level"] for c in candidates),
            )
            for flag in ("m69", "effects", "weaponGap"):
                fields[flag] = sum(len(c["lots"]) for c in candidates if c[flag])
            if fields != verified:
                raise ValueError("physical checks disagree")
            fields["placements"] = sum(
                len(c["slots"]) * len(c["lots"]) for c in candidates
            )
            fields["matchedOrder"] = sum(
                len(c["lots"]) for c in candidates if c["m69"] and c["m69SameOrder"]
            )
            writer.writerow(fields)
            print(json.dumps(sample(row)), file=orders)
            totals.update(
                {
                    k: v
                    for k, v in fields.items()
                    if k not in ("snapshot", "realm", "max", "slots")
                }
            )
    print(dict(totals))


if __name__ == "__main__":
    report(Path(sys.argv[1]))
