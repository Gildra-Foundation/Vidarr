"""Check independent attack, spell, healing and resistance channels on real base listings."""
import argparse
import gzip
import json
import math
from pathlib import Path
import tempfile

from auctions import equipment, with_gear
from calibrate import Scorer, SLOTS, preset
from market_stats import changes_for, market_components
from verify_auctions import read_catalog
from verify_ratings import catalog

# EU 111 snapshot. Keep the item's remaining stats and weapon properties in both arms of the test.
CASES = (
    (274517, 393960110, 60000, "main_hand", "hunter-marksmanship", (14, 15), ("attackPower",)),
    (19048, 391746520, 420000, "feet", "warrior-fury", (14, 15), ("attackPower",)),
    (13001, 397977991, 699997, "finger1", "mage-fire", (4, 5), ("spellPower",)),
    (13001, 397977991, 699997, "finger1", "priest-holy", (4, 5), ("spellPower",)),
    (14106, 397017435, 119777, "chest", "warlock-destruction", (11,), ("shadowPower",)),
    (12414, 394531415, 19000, "legs", "warrior-fury", (32,33,34,35,36),
     tuple(s+"Resistance" for s in ("arcane","fire","frost","nature","shadow"))),
)


def sheet(raw):
    # The shared engine has two internal terms for one spell-healing adjustment.
    out = raw.copy()
    adjustment = out.pop("healingPower",0) - out.pop("spellDamageOnly",0)
    if adjustment:
        out["effectiveHealingAdjustment"] = adjustment
    return {k:v for k,v in out.items() if v}


def verify(bundle, db, snapshot):
    data = bundle/"data"
    records,_,_ = read_catalog(bundle,db)
    with gzip.open(snapshot) as src:
        lots = {r["id"]:r for r in json.load(src)["auctions"]}
    original_items = (data/"items.json").read_bytes()
    reports = []
    for item_id, lot_id, price, slot, spec, indices, fields in CASES:
        lot = lots[lot_id]
        if lot["item"] != {"id":item_id} or (lot["buyout"],lot["quantity"]) != (price,1):
            raise ValueError(f"Wrong auction receipt {lot_id}")
        scaling = records[item_id]["scalingOptions"]["0"]
        raw = {str(i):scaling["stats"][str(i)] for i in indices}
        changes = market_components(raw,"spec")
        items = json.loads(original_items)
        item = next(i for i in items["items"] if i["id"] == item_id)
        if item_id == 274517:
            for field in ("weaponDamageMin","weaponDamageMax"):
                assert item[field] == scaling[field]
            assert item["weaponSpeed"] == records[item_id]["weaponSpeed"]
        if item["effects"] and item["effects"] != ["Equip: +36 Shadow Spell Damage"]:
            raise ValueError("Unexpected additional effect")
        item["effects"] = []
        for field in fields:
            item["stats"].pop(field)
        engine,profile = preset(data,spec)
        gear = equipment(engine,profile)
        gear[slot] = item_id
        profile = with_gear(engine,dict(profile,seed=1541103,iterations=96,duration=120),gear)
        with Scorer(bundle) as scorer:
            actual = scorer.score(engine,profile)
        with tempfile.TemporaryDirectory() as working:
            reduced = Path(working)/"reduced"
            catalog(reduced,data,items)
            with Scorer(bundle,reduced) as scorer:
                low = scorer.score(engine,profile)
                restored = scorer.score(engine,profile,dict(slot=SLOTS[slot], changes=changes))
                if sheet(restored["stats"]) != sheet(actual["stats"]) or restored["scores"] != actual["scores"]:
                    raise ValueError(f"Permanent stats diverged for {item_id}, {spec}")
                if 14 in indices:
                    # An isolated melee point must leave ranged AP alone. The real item grants both.
                    for name,expected in (("StatAttackPower",(1,0)),("StatRangedAttackPower",(0,1))):
                        independent = scorer.score(engine,profile,dict(slot=SLOTS[slot],changes=changes_for(name,1,engine)))
                        delta = tuple(independent["stats"][k]-low["stats"][k] for k in ("attackPower","rangedAttackPower"))
                        if not all(math.isclose(a,b,abs_tol=1e-10) for a,b in zip(delta,expected,strict=True)):
                            raise ValueError((spec,name,delta))
                if 5 in indices:
                    for name,expected in (("StatSpellDamage",(1,0)),("StatHealingPower",(0,1))):
                        probe = scorer.score(engine,profile,dict(slot=SLOTS[slot],changes=changes_for(name,1,engine)))
                        def power(result):
                            stats = result["stats"]
                            sp = stats["spellPower"]
                            return sp, sp+stats.get("healingPower",0)-stats.get("spellDamageOnly",0)
                        delta = [a-b for a,b in zip(power(probe),power(low),strict=True)]
                        if not all(math.isclose(a,b,abs_tol=1e-10) for a,b in zip(delta,expected,strict=True)):
                            raise ValueError((spec,name,delta))
        reports.append(dict(spec=spec,lot=lot_id,copper=price,item=item_id,slot=slot,marketStats=raw,
                            nativeBonus=changes,identicalFights=len(actual["scores"])))
    return reports


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bundle","db","snapshot"):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.bundle,args.db,args.snapshot),indent=2))
