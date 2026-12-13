"""Use the reviewed combat revision for raid loot and imported raid effects."""
import hashlib
import json
from pathlib import Path

from variants import MarketCatalog, raid_effects

REVISION = "b493565a7fd2627997bb742643b360eb11ef4d6d"
BUNDLE = Path(__file__).with_name("raid-engine")
DIGESTS = {
    "score": "74948c2d8276828d4fb21d88116d0cfc0820c9e7d9770acc4f9a7ab5aa0568df",
    "set-delta": "d7fdbe38753ba73709f7acf303e376ddb9d1e5f4e2c73e0e36ec782208add47e",
    "db.json": "46809bdbf6b220fc0ceef929222374082b16c48b3de92b9b9a7138fd1de7739d",
}


def check_bundle(bundle):
    if (bundle/"WOWSIMS-REVISION").read_text().strip() != REVISION:
        raise ValueError("Wrong Forever raid revision")
    for name, digest in DIGESTS.items():
        with (bundle/name).open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError("Unexpected raid binary or database: "+name)


def required(body):
    from loot_sources import locations
    if any(locations()[key]["kind"] == "raid" for key in body.get("locations", [])):
        return True
    effects = raid_effects()
    ids = {i["id"] for i in effects["items"] + effects["owned"]}
    player = body["profile"]["raid"]["parties"][0]["players"][0]
    return any(item.get("id") in ids for item in player["equipment"]["items"] + body.get("owned", []))


def combat_catalog(bundle, base):
    raw = (bundle/"db.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGESTS["db.json"]:
        raise ValueError("Unexpected raid database")
    doc = json.loads(raw)
    # Retain exactly the reviewed acquisition domain, with stats from this scorer.
    catalog = MarketCatalog([r for r in doc["items"] if r["id"] in base.items],
                            doc["randomSuffixes"], doc["enchants"])
    if catalog.items.keys() != base.items.keys():
        raise ValueError("Missing combat records")
    catalog.engine_revision = REVISION
    return catalog


def missing_summons(before, after):
    """No pet DPS without measured guardian swings or healing proc rates."""
    records = [{item.base for item in gear} for gear in (before, after)]
    missing = []
    if any({18202,18203,18204,18205} <= ids for ids in records):
        missing.append("eskhandar")
    if any(278551 in ids for ids in records):
        missing.append("whelpling")
    return missing
