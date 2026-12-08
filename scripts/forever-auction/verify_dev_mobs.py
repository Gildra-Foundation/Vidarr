"""Reproduce the six real DEV creature-specific searches and compare the prior release."""
import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
import statistics

from auctions import Buyouts
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import import_request
from native_loot import compare
from player_gear import PlayerGear, SLOTS
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import FIELDS, check, preset, require, run

CASES=(
    ("paladin-retribution",3,"Beast"),("paladin-retribution",3,"Dragonkin"),
    ("hunter-marksmanship",6,"Beast"),("paladin-retribution",6,"Beast"),
    ("rogue-combat",6,"Beast"),("rogue-combat",6,"Dragonkin"),
)


def request(spec,index,creature):
    p=control(spec,index)
    p["encounter"]["targets"][0]["mobType"]="MobType"+creature
    return p


def location(index):
    return "shadowfang-keep" if index==3 else "scarlet-monastery"


def capture(reports):
    rows=[]
    for spec,index,creature in CASES:
        job=run(dict(profile=request(spec,index,creature),source="loot",mode="full",
                     locations=[location(index)],slots=[index]))
        check(job["bestDps"],job)
        require(not job.get("native") if creature=="Beast" else job["native"]=={"unsupported":True},
                "Expected release before creature-specific support")
        rows.append(dict(spec=spec,creature=creature,foreignGuestHTTP=404,**{k:job[k] for k in FIELDS if k in job}))
    (reports/"forever-mob-before.json").write_text(json.dumps(rows,indent=2)+"\n")


def replay(reports,reference,native,database):
    catalog=MarketCatalog.load(database)
    before=json.loads((reports/"forever-mob-before.json").read_bytes())
    after=json.loads((reports/"forever-mob-dev.json").read_bytes())
    verified=[]
    def primary(r):
        return {k:v for k,v in r.items() if k not in ("revision","native","rows")}
    with Reference(reference/"score") as engine:
        for (spec,index,creature),old,row in zip(CASES,before,after,strict=True):
            ident=6314 if index==3 else 7756
            zone=location(index)
            require(primary(old)==primary(row) and old["revision"]!=row["revision"],"Primary results changed")
            require(row["spec"]==spec and row["creature"]==creature and row["engineRevision"]==WOWSIMS
                    and row["source"]=="loot" and row["mode"]=="full" and row["slots"]==[index]
                    and row["locations"]==[zone] and row["budgetCopper"]==0 and row["domainExhausted"]
                    and row["scored"]==(2 if spec=="rogue-combat" else 3),"Control search changed")
            winner=row["bestDps"]
            check(winner,row)
            change,=winner["changes"]
            require(change["slot"]==SLOTS[index] and change["oldItem"]=={} and change["item"]=={"id":ident}
                    and change["acquisition"]=="loot" and not winner["purchases"],"Wrong creature drop")
            p=import_request(request(spec,index,creature))
            player=PlayerGear(p,catalog)
            p["simOptions"]=dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            trial=deepcopy(p)
            trial["raid"]["parties"][0]["players"][0]["equipment"]["items"][index]={"id":ident}
            a,b=engine.score(p),engine.score(trial)
            delta=[y-x for x,y in zip(a,b,strict=True)]
            values=[statistics.mean(a),statistics.mean(b),statistics.mean(delta),
                    statistics.stdev(delta)/math.sqrt(len(delta))]
            actual=[row["baselineDps"],winner["dps"],winner["gain"],winner["gainStandardError"]]
            require(len(delta)==750 and all(math.isclose(x,y,abs_tol=1e-8,rel_tol=0)
                    for x,y in zip(values,actual,strict=True)),"Different WoWSims samples")
            book=Buyouts([])
            add_drops(book,[zone],player.faction)
            try:
                result=compare(native,spec,player,book,winner["changes"],winner=winner,
                               budget=0,slots=[index],verify=True)
            except ValueError as exc:
                if spec!="hunter-marksmanship" or str(exc)!="Unverified creature placement":
                    raise
                result={"unsupported":True}
            else:
                require(spec!="hunter-marksmanship" and result["bonusActive"] is (creature=="Beast")
                        and result["targetType"]==(1 if creature=="Beast" else 3),"Wrong target")
                preset(row,spec,"bestDps","native")
            require(json.loads(json.dumps(result))==row["native"],"Different native simulation")
            verified.append(dict(spec=spec,goal="bestDps",creature=creature,changes={str(index):change["item"]},
                baseline=values[0],dps=values[1],gain=values[2],standardError=values[3],presetCheck=result))
            print(spec,creature,ident,values[2],result.get("gain","declined"),flush=True)
    proof=dict(engine=WOWSIMS,revision=after[0]["revision"],iterations=750,seed=3241701,rows=verified)
    (reports/"forever-mob-replay.json").write_text(json.dumps(proof,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports",type=Path,required=True)
    sub=parser.add_subparsers(dest="action",required=True)
    sub.add_parser("before")
    cmd=sub.add_parser("replay")
    for flag in ("reference","native","database"):
        cmd.add_argument("--"+flag,type=Path,required=True)
    args=vars(parser.parse_args())
    (capture if args.pop("action")=="before" else replay)(**args)
