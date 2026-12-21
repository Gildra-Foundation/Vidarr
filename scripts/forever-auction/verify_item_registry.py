"""Cross-check explicit WoWSims handlers and the before/after IDs in DEV results."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from inventory import WOWSIMS
from loot_catalog import VERIFIED
from variants import CATALOG_SHA256, MarketCatalog

# Hash of the reviewed sorted IDs, not a claim that each effect is fully modeled.
REGISTERED = "9512df3da4b8b3fa72ff02abc9a03f057f687bed4f9a38451099b2bcfdc918ed"
SERIES = {
    "armor": 5,
    "bag": 1,
    "bank": 1,
    "counts": 2,
    "creature-slots": 8,
    "hands": 11,
    "hunter": 2,
    "mixed": 1,
    "mob": 6,
    "nine": 9,
    "renamed": 2,
    "roll": 1,
    "set": 2,
    "threshold": 2,
    "uldaman": 4,
}


def registry(bundle, database):
    if (bundle / "WOWSIMS-REVISION").read_text().strip() != WOWSIMS:
        raise ValueError("Wrong engine")
    items = MarketCatalog.load(database).items
    sources = json.loads(VERIFIED.read_bytes())["sources"]
    ids = sorted(
        {
            d["id"]
            for z in sources.values()
            if z["kind"] == "dungeon"
            for d in z["drops"]
        }
    )
    raw = subprocess.check_output(
        [bundle / "item-registry"], input=json.dumps(ids).encode()
    )
    result = json.loads(raw)
    if (
        len(ids) != 928
        or set(result) != set(map(str, ids))
        or any(type(v) is not bool for v in result.values())
    ):
        raise ValueError("Incomplete registry")
    registered = [n for n in ids if result[str(n)]]
    if hashlib.sha256(json.dumps(registered).encode()).hexdigest() != REGISTERED:
        raise ValueError("Review changed item handlers")
    effects = [n for n in ids if items[n].get("itemEffects")]
    if len(effects) != 185 or not set(registered) <= set(effects):
        raise ValueError("Unexpected effect metadata")
    return [
        {
            "id": n,
            "name": items[n]["name"],
            "registered": result[str(n)],
            "effects": [e["buffId"] for e in items[n].get("itemEffects", [])],
        }
        for n in ids
    ]


def checked_pair(swap, unregistered):
    old = swap["oldItem"].get("id")
    new = swap["item"]["id"]
    for ident in [old, new] if "id" in swap["oldItem"] else [new]:
        if type(ident) is not int or ident <= 0 or ident in unregistered:
            raise ValueError(f"Review effect on {old} -> {new}")
    return [old, new]


def selections(reports, unregistered):
    worker = json.loads((reports / "dev-smoke.json").read_bytes())["foreverWorker"]
    checks = []
    for name, count in SERIES.items():
        data = json.loads((reports / f"forever-{name}-dev.json").read_bytes())
        runs = data if isinstance(data, list) else [data]
        if len(runs) != count:
            raise ValueError(f"{name} incomplete")
        for index, run in enumerate(runs):
            if run["revision"] != worker:
                raise ValueError(f"Stale {name} search")
            for mode in ("bestDps", "bestValue") if name == "mixed" else ("bestDps",):
                pairs = [
                    checked_pair(swap, unregistered) for swap in run[mode]["changes"]
                ]
                checks.append(
                    {"series": name, "index": index, "mode": mode, "pairs": pairs}
                )
    if sum(len(r["pairs"]) for r in checks) != 58:
        raise ValueError("Incomplete replacement list")
    return {"worker": worker, "checks": checks}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for flag in ("bundle", "database", "reports"):
        p.add_argument("--" + flag, required=True, type=Path)
    args = p.parse_args()
    rows = registry(args.bundle, args.database)
    unknown = {r["id"] for r in rows if r["effects"] and not r["registered"]}
    results = selections(args.reports, unknown)
    doc = dict(revision=WOWSIMS, catalog=CATALOG_SHA256, items=rows, **results)
    (args.reports / "item-registry.json").write_text(json.dumps(doc, indent=2) + "\n")
    print(
        len(rows),
        len(unknown),
        len(results["checks"]),
        sum(len(r["pairs"]) for r in results["checks"]),
    )
