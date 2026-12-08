"""Check below-threshold projections on the separate Retribution engine."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer
from loot_sources import locations
from market_jobs import import_request
from native_loot import NATIVE_SLOTS, catalog_data
from native_piercing import REVISIONS, STAT, projected, total, validate_target
from player_gear import PlayerGear
from reference_calibrate import Reference, perturb
from variants import MarketCatalog, Variant
from verify_bonus_armor import read_stats
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data


def verify(database,bundle,diagnostic,reference,stats,report):
    for path in (bundle,diagnostic):
        require((path/"FOREVERSIMS-REVISION").read_text().strip()==REVISIONS["native"],"Wrong native revision")
    for path in (reference,stats):
        require((path/"WOWSIMS-REVISION").read_text().strip()==REVISIONS["reference"],"Wrong Go revision")
    catalog = MarketCatalog.load(database)
    spec = "paladin-retribution"
    engine, profile, original, player = dict(controls(bundle,catalog))[spec]
    profile.update(iterations=750,seed=3241701,duration=120)
    require(engine=="paladin" and total(catalog,original)==0,"Review dedicated baseline")
    domain = sorted({d["id"] for z in locations().values() for d in z["drops"]
                     if catalog.raw_stats(Variant(d["id"])).get(STAT) and "alliance" not in d.get("friendly",[])})
    places, rows, records = [], [], {}
    for i in domain:
        for index in player.eligible_slots(catalog.items[i]):
            slot = NATIVE_SLOTS[index]
            gear = original | {slot:i}
            if not EquipLimits(catalog.items).valid(gear):
                require(i==18695 and index==15,"Unexpected exclusion")
                continue
            records[i] = projected(catalog,spec,gear,slot)
            places.append((i,index,slot,gear))
    require(len(places)==17,"Review Paladin domain")
    q = import_request(deepcopy(player.request))
    validate_target(q["encounter"])
    q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
    unit = q["raid"]["parties"][0]["players"][0]
    with (catalog_data(bundle,engine,set(records),list(records.values())) as data,
          neutral_data(data,{r["id"] for r in records.values()}) as blank,
          Scorer(bundle,data) as direct, Scorer(diagnostic,data) as counter, Scorer(bundle,blank) as probe,
          Reference(reference/"score") as fight,
          subprocess.Popen([stats/"stats"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc):
        try:
            for i,index,slot,gear in places:
                unit["equipment"]["items"] = [{"id":gear[k]} if gear.get(k) else {} for k in list(gear)]
                current = PlayerGear(q,catalog)
                require(current.valid(current.original) and current.original[index].base==i,"Illegal reference gear")
                points = total(catalog,gear)
                without = perturb(q,STAT,-points,index)
                require(0<points<=5 and read_stats(proc,q)[STAT]==points and read_stats(proc,without)[STAT]==0,
                        "Different gear stat")
                full, minus = fight.score(q),fight.score(without)
                require(full==minus and min(full)>0,"Piercing changed the reference fights")
                record = records[i]
                native = gear | {slot:record["id"]}
                trial = with_gear(engine,profile,native)
                result = direct.score(engine,trial)
                observed = counter.score(engine,trial)
                require(observed.pop("placement")==native,"Unexpected native equipment")
                require(observed.pop("attempts")==observed.pop("starts")==0,"Unexpected shared path")
                injected = probe.score(engine,trial,dict(slot=slot,changes=record["stats"]))
                require(result==observed==injected and min(result["scores"])>0,"Different Paladin contribution")
                rows.append(dict(spec=spec,id=i,slot=slot,points=points,item=digest(catalog.items[i]),
                                 row=digest(record),trial=digest(trial),result=digest(result),probe=digest(injected),
                                 full=digest(full),minus=digest(minus)))
                print("OK",spec,i,slot,points,flush=True)
        finally:
            proc.stdin.close()
    require(proc.returncode==0,"Reference stat failure")
    report.write_text(json.dumps(dict(**REVISIONS,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","diagnostic","reference","stats","report"):
        parser.add_argument("--"+key,type=Path,required=True)
    verify(**vars(parser.parse_args()))
