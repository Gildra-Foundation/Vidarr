"""Check whether Energetic Rod wins in complete dungeon pools."""
import argparse
import json
from pathlib import Path
from statistics import mean

from calibrate import digest,paired
from market_search import domains
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import FIELDS,check,require,run
from verify_ironweave_ranking import inputs
from verify_rod_effect import ROD

SPECS = ("druid-balance","priest-shadow","shaman-elemental","paladin-retribution","rogue-combat","warrior-fury")


ZONES = {18321:"dire-maul",273827:"the-stockade",273137:"wailing-caverns"}
CASES = {f"{spec}-{i}":(spec,i,15 if i==273137 else 14)
         for i in ZONES for spec in (SPECS if i==ROD else SPECS[-2:])}


def body(key):
    spec,i,index = CASES[key]
    return dict(profile=control(spec,index),source="loot",mode="full",slots=[index],locations=[ZONES[i]])


def measure(folder,database,bundle,*,cases=CASES,make_body=body,baseline_id=0):
    catalog = MarketCatalog.load(database)
    with Reference(bundle/"score") as direct:
        for key,(spec,i,index) in cases.items():
            player,book = inputs(key,catalog,make_body)
            base = player.fight(direct,player.original)
            require(len(base)==750 and min(base)>0 and (player.original[index].base or 0)==baseline_id,"Wrong baseline")
            rows,rejected = [],[]
            for option in domains(player,book,[index],0)[index]:
                if option==player.original[index]:
                    continue
                gear = player.original[:index]+(option,)+player.original[index+1:]
                if not player.valid(gear) or player.receipt(gear,book,0)!=(0,()):
                    rejected.append(option.base)
                    continue
                scores = player.fight(direct,gear)
                require(len(scores)==750 and min(scores)>0,"Invalid samples")
                rows.append(dict(id=option.base,dps=mean(scores),sha=digest(scores),**paired(base,scores,1)))
            require(i in {r["id"] for r in rows},"Missing candidate")
            best = max((r for r in rows if r["dpsPerUnit"]>1.96*r["standardError"]),key=lambda r:r["dps"],default=None)
            data = dict(spec=spec,base=digest(base),baseline=mean(base),rows=rows,rejected=rejected,winner=best and best["id"])
            (folder/f"{key}.json").write_text(json.dumps(data,indent=2)+"\n")
            print(key,len(rows),data["winner"],flush=True)


def capture(folder,revision,*,cases=CASES,make_body=body):
    for key,(spec,i,index) in cases.items():
        job = run(make_body(key))
        data = {k:job[k] for k in FIELDS+("visited","domainSize","effectRevision") if k in job}
        (folder/f"{key}.json").write_text(json.dumps(dict(data,foreignGuestHTTP=404),indent=2)+"\n")
        best = job["bestDps"]
        require(job["revision"]==revision and job["domainExhausted"]
                and job["visited"]==int(job["domainSize"]) and job["simulationFights"]==750*job["scored"],
                "Incomplete search")
        if best["changes"]:
            check(best,job)
        else:
            require(best["gain"]==0 and "native" not in job,"Wrong empty result")
        print(key,job["scored"],best["gain"],flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--database",type=Path)
    parser.add_argument("--bundle",type=Path)
    parser.add_argument("--revision")
    args = parser.parse_args()
    args.folder.mkdir(exist_ok=True)
    if args.revision:
        capture(args.folder,args.revision)
    else:
        measure(args.folder,args.database,args.bundle)
