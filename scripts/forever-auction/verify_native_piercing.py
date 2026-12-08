"""Measure the complete native loadout against Go stat totals and Rust per-hit controls."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess
from statistics import mean

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer, SLOTS
from inventory import FOREVERSIMS, WOWSIMS
from loot_sources import locations
from market_jobs import import_request
from native_loot import NATIVE_SLOTS, catalog_data
from native_piercing import STAT, projected, total, validate_target
from variants import CATALOG_SHA256, MarketCatalog, Variant
from verify_bonus_armor import read_stats
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data
from verify_native_hands import check_state


def verify(database,bundle,diagnostic,stats,report,specs):
    for path in (bundle,diagnostic):
        require((path/"FOREVERSIMS-REVISION").read_text().strip()==FOREVERSIMS,"Unknown native build")
    require((stats/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Unknown stat engine")
    catalog = MarketCatalog.load(database)
    domain = sorted({d["id"] for z in locations().values() for d in z["drops"]
                     if catalog.raw_stats(Variant(d["id"])).get(STAT) and "alliance" not in d.get("friendly",[])})
    require(len(domain)==19,"Changed item domain")
    rows, rejected = [], []
    limits = EquipLimits(catalog.items)
    with subprocess.Popen([stats/"stats"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc:
        try:
            for spec,(engine,profile,original,player) in controls(bundle,catalog):
                if spec.endswith("-orc-control") or (specs and spec not in specs):
                    continue
                q = import_request(deepcopy(player.request))
                validate_target(q["encounter"])
                # Measure the gear alone. The reference fire mage's Arcane Subtlety
                # is absent from the pinned native build.
                unit = q["raid"]["parties"][0]["players"][0]
                unit["talentsString"] = ""
                def equipment_points(gear):
                    unit["equipment"]["items"] = [{"id":gear[k]} if gear.get(k) else {} for k in NATIVE_SLOTS]
                    return read_stats(proc,q)[STAT]
                profile.update(iterations=750,seed=3241701,duration=120)
                require(equipment_points(original)==total(catalog,original)==(3 if spec=="mage-fire" else 0),
                        "Different baseline piercing")
                records = {}
                placements = []
                for i in domain:
                    for idx in player.eligible_slots(catalog.items[i]):
                        slot = NATIVE_SLOTS[idx]
                        gear = original | {slot:i}
                        if engine!="spec" or i in original.values() or not limits.valid(gear):
                            rejected.append([spec,i,slot,"dedicated" if engine!="spec" else "equipment"])
                            continue
                        row = projected(catalog,spec,gear,slot)
                        require(records.setdefault(i,row)==row,"Ambiguous total")
                        require(equipment_points(gear)==row["gildraSpellPiercing"],"Different trial piercing")
                        placements.append((i,slot,gear))
                print(spec,len(placements),flush=True)
                if not placements:
                    continue
                plain = [{k:v for k,v in r.items() if k!="gildraSpellPiercing"} for r in records.values()]
                with (catalog_data(bundle,engine,set(records),list(records.values())) as data,
                      catalog_data(bundle,engine,set(records),plain) as stripped,
                      neutral_data(data,set(records)) as blank,
                      Scorer(bundle,data) as direct, Scorer(diagnostic,data) as counter,
                      Scorer(bundle,blank) as probe, Scorer(bundle,stripped) as without):
                    for i,slot,gear in placements:
                        row = records[i]
                        trial = with_gear(engine,profile,gear)
                        actual = direct.score(engine,trial)
                        measured = counter.score(engine,trial)
                        starts, attempts = measured.pop("starts"), measured.pop("attempts")
                        require(starts==750 and (slot!="ranged" or attempts==0),"Unexpected rotation")
                        if NATIVE_SLOTS.index(slot)>=14:
                            check_state(engine,gear,slot,row,catalog.items[i],actual,measured)
                        else:
                            require(measured.pop("placement")["ids"]==[x for x in gear.values() if x]
                                    and measured==actual,"Different diagnostic loadout")
                        injected = probe.score(engine,trial,dict(slot=SLOTS[slot],changes=row["stats"]))
                        base = without.score(engine,trial)
                        require(injected==actual and min(actual["scores"])>0,"Different native stats")
                        res = actual["piercing"]
                        active = res["points"]>=6
                        changed = sum(a!=b for a,b in zip(actual["scores"],base["scores"],strict=True))
                        require(res["points"]==row["gildraSpellPiercing"] and bool(changed)==active
                                and bool(sum(res["rolls"]))==active and
                                all(v==actual[k] for k,v in base.items() if k!="scores"),"Different piercing response")
                        if active:
                            require(min(res["rolls"])>0 and res["skipped"]>0 and
                                    all(a>=b for a,b in zip(actual["scores"],base["scores"],strict=True)),
                                    "Unexpected damage distribution")
                        rows.append(dict(spec=spec,id=i,slot=slot,points=res["points"],counts=res,
                                         attempts=attempts,changed=changed,delta=mean(actual["scores"])-mean(base["scores"]),
                                         item=digest(catalog.items[i]),row=digest(row),trial=digest(trial),
                                         result=digest(actual),probe=digest(injected),without=digest(base)))
                        print("OK",spec,i,slot,changed,flush=True)
        finally:
            proc.stdin.close()
    require(proc.returncode==0,"Stat engine failed")
    report.write_text(json.dumps(dict(catalog=CATALOG_SHA256,native=FOREVERSIMS,reference=WOWSIMS,
                                      rows=rows,rejected=rejected),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","diagnostic","stats","report"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--specs",nargs="+")
    verify(**vars(parser.parse_args()))
