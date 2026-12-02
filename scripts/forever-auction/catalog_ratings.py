"""Reconcile permanent level-60 combat ratings on unconditional base items."""
import argparse
import gzip
import json
import re
from pathlib import Path

from inventory import FOREVERSIMS, WOWSIMS, blob
from market_stats import INVENTORY, RATING_INPUTS, changes_for

REFERENCE = Path(__file__).with_name("base-item-ratings.json.gz")
# Only reconcile items with unambiguous permanent source stats. A separate
# auction variant resolver must handle suffixes, conditional effects and skill.
STATIC_EQUIP = re.compile(
    r"Equip: (?:Improves your chance to (?:hit|get a critical strike)(?: with spells)? by [\d.]+%"
    r"|Increases your chance to (?:dodge|parry|block)(?: (?:an )?attack(?:s)?(?: with a shield)?)? by [\d.]+%"
    r"|Increased Defense \+[\d.]+)\.?", re.IGNORECASE
)


def generate(forever, wow):
    db = json.loads(blob(wow, WOWSIMS, "assets/database/db.json"))
    originals = {}
    for filename in ("items.json", "engine-items-extra.json"):
        for item in json.loads(blob(forever, FOREVERSIMS, "web/data/" + filename))["items"]:
            originals[item["id"]] = item
    by_index = {str(INVENTORY["marketStatIndices"][stat]):stat for stat in RATING_INPUTS}
    result = {}
    for item in db["items"]:
        original = originals.get(item["id"])
        if set(item["scalingOptions"]) != {"0"}:
            continue
        scaling = item["scalingOptions"]["0"]
        if not original or original["name"] != item["name"] or original.get("set"):
            continue
        if any(item.get(k) for k in ("setId", "setName", "itemEffects", "procRate", "randomSuffixOptions",
                                     "pseudoStats", "areaTypes", "mobTypes", "creatureFamilies")):
            continue
        if any(scaling.get(k) for k in ("areaStats", "mobTypeStats", "weaponSkills")):
            continue
        if any(not STATIC_EQUIP.fullmatch(e) for e in original.get("effects", [])):
            continue
        raw = scaling.get("stats", {})
        changes = {}
        for index, name in by_index.items():
            if raw.get(index):
                changes.update(changes_for(name, raw[index], "spec"))
                if name == "StatHitRating":
                    changes["rangedHit"] = 0  # The shared engine inherits melee hit.
        if changes:
            result[str(item["id"])] = changes
    return dict(foreverSims=FOREVERSIMS,wowSims=WOWSIMS,items=result)


def install(directory, reference):
    found = set()
    for name in ("items.json", "engine-items-extra.json"):
        path = directory/name
        document = json.loads(path.read_text())
        for item in document["items"]:
            key = str(item["id"])
            if key in reference["items"]:
                found.add(key)
                changes = reference["items"][key]
                item.setdefault("stats", {}).update(changes)
                item["gildraMarketRatings"] = changes
        path.write_text(json.dumps(document, separators=(",", ":"), ensure_ascii=False))
    if found != set(reference["items"]):
        raise ValueError("Bundle and pinned rating inventory disagree")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    create = subs.add_parser("generate")
    create.add_argument("forever",type=Path)
    create.add_argument("wow",type=Path)
    create.add_argument("--check",action="store_true")
    subs.add_parser("install").add_argument("data",type=Path)
    args = parser.parse_args()
    if args.action == "generate":
        reference = generate(args.forever, args.wow)
        if args.check:
            if json.loads(gzip.decompress(REFERENCE.read_bytes())) != reference:
                raise SystemExit("Committed item ratings differ from pinned inputs")
        else:
            REFERENCE.write_bytes(gzip.compress(json.dumps(reference,sort_keys=True).encode(),mtime=0))
    else:
        install(args.data, json.loads(gzip.decompress(REFERENCE.read_bytes())))
