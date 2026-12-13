"""Reproduce the empty-slot cases, including no recommendation when gain is zero."""
import argparse
import json
from pathlib import Path
from statistics import mean

from calibrate import digest,paired
from market_search import domains
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import FIELDS,run,require,check
from verify_ironweave_ranking import inputs

REJECTED = {17744:[272438],273839:[22339]}
CASES = {
    17744:("mage-fire","maraudon",13,3),
    273089:("mage-fire","wailing-caverns",7,2),
    273293:("hunter-marksmanship","the-deadmines",5,2),
    273839:("mage-fire","blackfathom-deeps",10,3),
}


def body(i):
    spec,zone,slot,_ = CASES[i]
    return dict(profile=control(spec,slot),source="loot",mode="full",slots=[slot],locations=[zone])


def measure(database,bundle,folder):
    catalog = MarketCatalog.load(database)
    results = {}
    with Reference(bundle/"score") as direct:
        for i,(_,zone,slot,count) in CASES.items():
            player,book = inputs(i,catalog,body)
            base = player.fight(direct,player.original)
            rows,rejected = [],[]
            for option in domains(player,book,[slot],0)[slot]:
                if option==player.original[slot]:
                    continue
                gear = player.original[:slot]+(option,)+player.original[slot+1:]
                if not player.valid(gear):
                    require(option in player.original,"Unexpected nonduplicate restriction")
                    rejected.append(option.base)
                    continue
                require(player.receipt(gear,book,0)==(0,()),"Invalid candidate")
                scores = player.fight(direct,gear)
                require(len(scores)==len(base)==750 and min(scores+base)>0,"Incomplete trials")
                rows.append(dict(id=option.base,dps=mean(scores),sha=digest(scores),**paired(base,scores,1)))
                print(i,option.base,rows[-1]["dpsPerUnit"],flush=True)
            require(rejected==REJECTED.get(i,[]) and len(rows)+len(rejected)==count-1 and i in {r["id"] for r in rows},"Wrong candidate pool")
            best = max((r for r in rows if r["dpsPerUnit"]>1.96*r["standardError"]),key=lambda r:r["dps"],default=None)
            results[i] = dict(rows=rows,rejected=rejected,baseline=mean(base),winner=best and best["id"])
    (folder/"complete.json").write_text(json.dumps(results,indent=2)+"\n")


def capture(folder,revision):
    folder.mkdir(exist_ok=True)
    for i,(_,zone,slot,count) in CASES.items():
        job = run(body(i))
        data = {k:job[k] for k in FIELDS+("visited","domainSize","effectRevision") if k in job}
        (folder/f"{i}.json").write_text(json.dumps(dict(data,foreignGuestHTTP=404),indent=2)+"\n")
        best = job["bestDps"]
        require(job["revision"]==revision and job["domainExhausted"]
                and job["scored"]==2 and job["visited"]==int(job["domainSize"])==count
                and job["simulationFights"]==1500,"Incomplete search")
        if best["changes"]:
            check(best,job)
        else:
            require(best["gain"]==best["copper"]==0 and "native" not in job,"Wrong empty result")
        print(i,job["scored"],best["gain"],flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--database",type=Path)
    parser.add_argument("--bundle",type=Path)
    parser.add_argument("--revision")
    args = parser.parse_args()
    if args.revision:
        capture(args.folder,args.revision)
    else:
        measure(args.database,args.bundle,args.folder)
