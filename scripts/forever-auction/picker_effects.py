"""List effects without a per-item handler in the exact WoWSims build used for DPS."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from inventory import WOWSIMS
from variants import CATALOG_SHA256, MarketCatalog

OUTPUT = (
    Path(__file__).resolve().parents[2]
    / "apps/web/data/wow/forever/picker-effects.json"
)
REGISTERED = "523317f153e169a06780833e5f221154fe61777c0a9bead5352b7b8c48ad3809"


def review(ids, result):
    if (
        len(ids) != 894
        or len(result) != len(ids)
        or set(result) != set(map(str, ids))
        or any(type(v) is not bool for v in result.values())
    ):
        raise ValueError("Incomplete WoWSims registry")
    registered = [n for n in ids if result[str(n)]]
    if hashlib.sha256(json.dumps(registered).encode()).hexdigest() != REGISTERED:
        raise ValueError("Review updated WoWSims item handlers")
    return [n for n in ids if not result[str(n)]]


def generate(bundle, database):
    if (bundle / "WOWSIMS-REVISION").read_text().strip() != WOWSIMS:
        raise ValueError("Wrong WoWSims build")
    items = MarketCatalog.load(database).items
    ids = sorted(n for n, item in items.items() if item.get("itemEffects"))
    raw = subprocess.check_output(
        [bundle / "item-registry"], input=json.dumps(ids).encode()
    )
    return {
        "engine": WOWSIMS,
        "catalog": CATALOG_SHA256,
        "unverified": review(ids, json.loads(raw)),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--bundle", type=Path, required=True)
    p.add_argument("--database", type=Path, required=True)
    p.add_argument("--write", action="store_true")
    args = p.parse_args()
    doc = generate(args.bundle, args.database)
    encoded = json.dumps(doc, separators=(",", ":")) + "\n"
    if args.write:
        OUTPUT.write_text(encoded)
    if OUTPUT.read_text() != encoded:
        raise ValueError("Stale picker effect list")
    print("Verified", len(doc["unverified"]), "IDs without explicit handlers")
