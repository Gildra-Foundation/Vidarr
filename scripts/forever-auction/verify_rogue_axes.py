"""Check the nine legal plain axe placements and reject invalid slot and class variants."""
import argparse
from pathlib import Path
import json
from statistics import mean

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer, SLOTS
from native_hands import translate
from native_loot import catalog_data, validate_set_change
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data
from verify_native_hands import check_state

ITEMS = (1292,5196,6692,18347,270256)
SPEC = "rogue-combat"


def rejected(scorer,engine,trial,i):
    try:
        scorer.score(engine,trial)
    except ValueError as exc:
        require(str(exc).startswith(f"Item {i} cannot be equipped in "),"Unexpected rejection")
        return str(exc)
    raise ValueError(f"Unexpected acceptance for {i}")


def verify(database,old,bundle,probe,folder):
    catalog = MarketCatalog.load(database)
    profiles = dict(controls(bundle,catalog))
    engine,profile,original,player = profiles[SPEC]
    profile.update(iterations=750,duration=120,seed=3241701)
    rows = [translate(catalog,i,engine,i) for i in ITEMS]
    with (catalog_data(bundle,engine,set(ITEMS),rows) as data,neutral_data(data,set(ITEMS)) as blank,
          Scorer(old,data) as prior,Scorer(bundle,data) as direct,Scorer(probe,data) as diagnostic,
          Scorer(bundle,blank) as neutral,(folder/"axes.jsonl").open("x") as report):
        base = with_gear(engine,profile,original)
        before = prior.score(engine,base)
        require(before==direct.score(engine,base),"Changed rogue baseline")
        total = 0
        for row in rows:
            i = row["id"]
            item = catalog.items[i]
            require(set(player.eligible_slots(item))==({14} if i==270256 else {14,15}),"Wrong primary rules")
            for slot in row["equipSlots"]:
                gear = validate_set_change(catalog,original,{slot:i})
                require(EquipLimits(catalog.items).valid(gear),"Illegal equipment")
                trial = with_gear(engine,profile,gear)
                error = rejected(prior,engine,trial,i)
                actual = direct.score(engine,trial)
                observed = diagnostic.score(engine,trial)
                starts,attempts = observed.pop("starts"),observed.pop("attempts")
                check_state(engine,gear,slot,row,item,actual,observed)
                bonus = dict(slot=SLOTS[slot],changes=row["stats"]) if row["stats"] else None
                restored = neutral.score(engine,trial,bonus)
                require(restored==actual and starts==len(actual["scores"])==750 and attempts>0 and
                        min(actual["scores"])>0,"Different samples")
                result = dict(id=i,slot=slot,prior=error,baseline=digest(before),trial=digest(trial),
                              after=digest(actual),restored=digest(restored),observed=digest(observed),
                              starts=starts,attempts=attempts,dps=mean(actual["scores"]))
                report.write(json.dumps(result)+"\n")
                report.flush()
                total += 1
                print(i,slot,attempts,flush=True)
        require(total==9,"Changed one-handed axe domain")
    invalid = {}
    i = ITEMS[0]
    for name,change,slot in (
        ("two-hand",dict(slot="Two-Hand"),"main_hand"),
        ("wrong-hand",dict(slot="Main Hand"),"off_hand"),
        ("wrong-class",dict(allowedClasses=["Warrior"]),"main_hand"),
        ("level",dict(requiredLevel=61),"main_hand"),
        ("unrecognized",dict(slot=""),"main_hand"),
        ("off-only",dict(slot="Off Hand"),"main_hand"),
        ("other-class",{},"main_hand"),
    ):
        spec = "mage-fire" if name=="other-class" else SPEC
        engine,profile,gear,_ = profiles[spec]
        trial = with_gear(engine,profile,gear|{slot:i})
        with catalog_data(bundle,engine,{i},[rows[0]|change]) as data,Scorer(bundle,data) as scorer:
            invalid[name] = rejected(scorer,engine,trial,i)
    (folder/"invalid.json").write_text(json.dumps(invalid,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","old","bundle","probe","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    verify(**vars(parser.parse_args()))
