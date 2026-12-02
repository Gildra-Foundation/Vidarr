"""Cross-check raw auction ratings against ordinary weapon equips in a hunter profile."""
import argparse
import gzip
import hashlib
import json
import math
import tempfile
from pathlib import Path

from calibrate import Scorer, preset
from market_stats import changes_for, market_components
from inventory import WOWSIMS, blob

# EU Alliance Nov 28 snapshot. Expected channel deltas are independent of the converter.
WEAPONS = (
    (318941146, 316600, 13052, "Warmonger", "StatHitRating", 30,
     {"meleeHit": 3, "rangedHit": 3, "spellHit": 3}, {"strength": 3, "meleeHit": 3, "spellHit": 3}),
    (318953087, 119000, 13036, "Assassination Blade", "StatCritRating", 14,
     {"meleeCrit": 1, "rangedCrit": 1, "spellCrit": 1},
     {"strength": 3, "meleeCrit": 1, "rangedCrit": 1, "spellCrit": 1}),
)


def catalog(root, source, items):
    root.mkdir()
    for path in source.glob("*.json"):
        if path.name != "items.json":
            (root/path.name).symlink_to(path.resolve())
    (root/"items.json").write_text(json.dumps(items))


def verify(bundle, checkout, snapshot):
    if checkout.is_file():
        source_bytes = checkout.read_bytes()
        if hashlib.sha256(source_bytes).hexdigest() != "1981c5fcee1e10265ba90436df9411c251892d39212f5aff98e3de3b44985234":
            raise ValueError("Reference database differs from pinned WoWSims revision")
        db = json.loads(source_bytes)
    else:
        db = json.loads(blob(checkout, WOWSIMS, "assets/database/db.json"))
    records = {r["id"]:r for r in db["items"]}
    with gzip.open(snapshot) as source:
        lots = {r["id"]:r for r in json.load(source)["auctions"]}
    source = bundle/"data"
    report = []
    for lot, copper, item_id, name, stat, amount, sheet, expected in WEAPONS:
        market = records[item_id]
        assert lots[lot]["buyout"] == copper and lots[lot]["item"] == {"id":item_id}
        assert market["name"] == name and not market.get("itemEffects")
        raw = market["scalingOptions"]["0"]["stats"]
        assert market_components(raw, "spec") == expected
        document = json.loads((source/"items.json").read_text())
        weapon = next(item for item in document["items"] if item["id"] == item_id)
        for key, value in expected.items():
            assert weapon["stats"][key] == value, (name,key)
        assert weapon["gildraMarketRatings"]
        for spec in ("hunter-marksmanship", "paladin-retribution"):
            engine, profile = preset(source, spec)
            profile.update(seed=614801, iterations=128, duration=120)
            if engine == "paladin":
                position = "main_hand"
                profile["gear"].update(main_hand=item_id, off_hand=0)
            else:
                position = "Main Hand"
                profile["gear_slots"] = [r for r in profile["gear_slots"] if r["slot"] != "Off Hand"]
                next(r for r in profile["gear_slots"] if r["slot"] == position)["id"] = item_id
            steps = changes_for(stat, amount, engine)
            # Zero only the chosen rating, preserving the actual item ID, static
            # tooltip handling, all other equipment and the whole encounter.
            with tempfile.TemporaryDirectory() as working:
                low = Path(working)/"low"
                low_doc = json.loads((source/"items.json").read_text())
                item = next(x for x in low_doc["items"] if x["id"] == item_id)
                for key in steps:
                    item["stats"][key] = item["gildraMarketRatings"][key] = 0
                catalog(low, source, low_doc)
                with Scorer(bundle, low) as scorer:
                    base = scorer.score(engine, profile)
                    result = scorer.score(engine, profile, dict(slot=position, changes=steps))
                with Scorer(bundle) as scorer:
                    ordinary = scorer.score(engine, profile)
            assert result["stats"] == ordinary["stats"] and result["scores"] == ordinary["scores"]
            if engine == "paladin":
                fields = {"meleeHit":"hit_chance","spellHit":"spell_hit_chance",
                          "meleeCrit":"crit_chance","spellCrit":"spell_crit_chance"}
                deltas = {fields[k]:v/100 for k,v in sheet.items() if k in fields}
            else:
                deltas = sheet
            for key, delta in deltas.items():
                actual = result["stats"][key]-base["stats"][key]
                assert math.isclose(actual, delta, abs_tol=1e-10), (spec,name,key,actual,delta)
            report.append(dict(lot=lot, copper=copper, item=item_id, name=name, spec=spec, raw=raw,
                               expectedSheetChanges=deltas, identicalFights=len(result["scores"])))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bundle", "wowsims", "snapshot"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.bundle, args.wowsims, args.snapshot), indent=2))
