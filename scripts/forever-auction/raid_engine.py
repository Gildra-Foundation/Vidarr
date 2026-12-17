"""Use the reviewed combat revision for raid loot and imported raid effects."""
import hashlib
import json
from pathlib import Path

from variants import MarketCatalog, raid_effects, raid_items
from raid_data import REVISION, DIGEST

BUNDLE = Path(__file__).with_name("raid-engine")
DIGESTS = {
    "score": "acb48f3a96f47e8682d1b3f045299f8c4cd2e0d57a55e323ff9c2887b1e06422",
    "set-delta": "211fcc5055184e194327f39a3afb284a7829ade90fcecb50ff0a07e16a12b860",
    "db.json": DIGEST,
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
    # The ordinary scorer predates HP5 and conditional raid bonuses. Use the raid scorer for these imports.
    ids.update(i["id"] for i in raid_items() if i.get("mobTypes") or i["scalingOptions"]["0"].get("stats", {}).get("39"))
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
    for item in raid_items() + raid_effects()["owned"]:
        actual = catalog.items[item["id"]]
        for field in ("scalingOptions", "weaponSpeed", "mobTypes", "itemEffects", "procRate"):
            if actual.get(field) != item.get(field):
                raise ValueError(f"Raid catalog mismatch for {item['id']}: {field}")
    catalog.engine_revision = REVISION
    return catalog


def missing_summons(before, after):
    """Report missing guardian swings or summons requiring healing casts in DPS rotations."""
    records = [{item.base for item in gear} for gear in (before, after)]
    missing = []
    if any({18202,18203,18204,18205} <= ids for ids in records):
        missing.append("eskhandar")
    if any(278551 in ids for ids in records):
        missing.append("whelpling")
    return missing
