"""Reproduce single-slot utility-item searches and reject a different encounter."""
import argparse
import json
from pathlib import Path
from statistics import mean, stdev
import math

from auctions import Buyouts
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import import_request
from native_loot import compare
from player_gear import PlayerGear, SLOTS
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_drop_equipment import candidates
from verify_dev_gear import FIELDS, check, preset, require, run

CASES = (
    ("shoulder","mage-fire",2,"shadowfang-keep",3748,3927),
    ("neck","mage-fire",1,"shadowfang-keep",273457,3914),
    ("belt","rogue-combat",7,"gnomeregan",274042,7361),
    ("plate","paladin-retribution",7,"gnomeregan",274042,7361),
    ("head","mage-fire",0,"shadowfang-keep",273645,4279),
    ("cloak","mage-fire",3,"razorfen-downs",10776,7355),
    ("duration","mage-fire",2,"shadowfang-keep",3748,3927),
)

ADDITIONAL_CASES = (
    ("seal","warrior-fury",10,"shadowfang-keep",6321,3887),
    ("seal-ret","paladin-retribution",10,"shadowfang-keep",6321,3887),
    ("spirit","priest-shadow",10,"razorfen-kraul",6693,4421),
    ("gloves","druid-balance",6,"the-stockade",273824,1716),
    ("treads","paladin-retribution",9,"blackfathom-deeps",273842,12902),
    ("treads-fury","warrior-fury",9,"blackfathom-deeps",273842,12902),
    ("duration","warrior-fury",10,"shadowfang-keep",6321,3887),
)


def cases(additional=False):
    for name,spec,index,zone,ident,npc in (ADDITIONAL_CASES if additional else CASES):
        profile = control(spec,index)
        if name=="duration":
            profile["encounter"]["duration"] = 121
        yield name,spec,ident,npc,dict(profile=profile,source="loot",mode="full",locations=[zone],slots=[index])


def capture(out, additional=False):
    for name,_,_,_,request in cases(additional):
        job = run(request)
        row = {k:job[k] for k in FIELDS if k in job}
        (out/(name+".json")).write_text(json.dumps(row,indent=2)+"\n")
        print(name,job["scored"],[r["item"]["id"] for r in job["bestDps"]["changes"]],
              job["bestDps"]["gain"],job.get("native",{}).get("gain"),flush=True)


def verify(out, before, database, reference, native, live, additional=False):
    require((reference/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Unexpected WoWSims")
    catalog = MarketCatalog.load(database)
    rows = []
    with Reference(reference/"score") as engine:
        for name,spec,ident,npc,request in cases(additional):
            previous = json.loads((before/(name+".json")).read_bytes())
            index, = request["slots"]
            require(previous["engineRevision"]==WOWSIMS and previous["source"]=="loot"
                    and previous["mode"]=="full" and previous["slots"]==[index]
                    and previous["locations"]==request["locations"] and previous["domainExhausted"]
                    and previous["scored"]==2 and previous["simulationFights"]==1500,
                    "Unexpected search domain")
            profile = import_request(request["profile"])
            profile["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            player = PlayerGear(profile,catalog)
            book = Buyouts([])
            add_drops(book,request["locations"],player.faction)
            trial, = [gear for i,k,gear,sources in candidates(player,book)
                      if k==index and i==ident and [s["npcId"] for s in sources]==[npc]]
            require(player.valid(player.original) and player.valid(trial),"Invalid equipment")
            left = player.fight(engine,player.original)
            right = player.fight(engine,trial)
            delta = [y-x for x,y in zip(left,right,strict=True)]
            gain, error = mean(delta), stdev(delta)/math.sqrt(750)
            w = previous["bestDps"]
            require(len(delta)==750 and abs(previous["baselineDps"]-mean(left))<1e-8,"Different baseline")
            expected = previous.copy()
            if w["changes"]:
                check(w,previous)
                change, = w["changes"]
                require(change["slot"]==SLOTS[index] and change["item"]=={"id":ident}
                        and change["oldItem"]=={} and [s["npcId"] for s in change["sources"]]==[npc]
                        and abs(w["dps"]-mean(right))<1e-8 and abs(w["gain"]-gain)<1e-8
                        and abs(w["gainStandardError"]-error)<1e-8 and previous.get("native")==
                        (None if name=="duration" else {"unsupported":True}),
                        "Different winner")
                try:
                    result = compare(native,spec,player,book,w["changes"],winner=w,slots=[index],verify=True)
                except ValueError as exc:
                    require(name=="duration" and str(exc)=="Unverified utility encounter",str(exc))
                else:
                    require(name!="duration" and result["unmodeledUtilitySpell"]==catalog.items[ident]["itemEffects"][0]["buffId"]
                            and result["emptySlots"]==[list(result["changes"])[0]],"Missing scope")
                    expected["native"] = json.loads(json.dumps(result))
                    preset(expected,spec,"bestDps","native")
            else:
                require(gain<=1.96*error and not w["gain"] and w["dps"]==previous["baselineDps"]
                        and "native" not in previous,"Missed confirmed upgrade")
            if live:
                job = json.loads((out/(name+".json")).read_bytes())
                require(job["revision"]!=previous["revision"] and job==expected | {"revision":job["revision"]},
                        "DEV differs from direct replay")
            rows.append(dict(case=name,spec=spec,id=ident,npc=npc,gain=gain,error=error,native=expected.get("native")))
            print(name,gain,expected.get("native",{}).get("gain"),flush=True)
    (out/"replay.json").write_text(json.dumps(rows,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    parser.add_argument("--capture",action="store_true")
    parser.add_argument("--live",action="store_true")
    for key in ("before","database","reference","native"):
        parser.add_argument("--"+key,type=Path)
    parser.add_argument("--additional",action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    if args.capture:
        capture(args.out,args.additional)
    else:
        verify(args.out,args.before,args.database,args.reference,args.native,args.live,args.additional)
