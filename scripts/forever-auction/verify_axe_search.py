"""Full dungeon pools for occupied rogue hands, checked before and after the patch."""
import argparse
import json
from pathlib import Path
from statistics import mean

from calibrate import digest,paired
from market_search import domains
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import check,FIELDS,require,run
from verify_ironweave_ranking import inputs

SPEC = "rogue-combat"
CASES = {"main":(14,"hall-of-thanes",271095,270256,2),"off":(15,"razorfen-kraul",5196,6692,3)}


def body(key):
    index,zone,old,_,_ = CASES[key]
    profile = control(SPEC,index)
    profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][index] = {"id":old}
    return dict(profile=profile,source="loot",mode="full",slots=[index],locations=[zone])


def measure(folder,database,bundle):
    catalog = MarketCatalog.load(database)
    with Reference(bundle/"score") as direct:
        for key,(index,_,old,winner,count) in CASES.items():
            player,book = inputs(key,catalog,body)
            base = player.fight(direct,player.original)
            rows = []
            for option in domains(player,book,[index],0)[index]:
                gear = player.original[:index]+(option,)+player.original[index+1:]
                if not player.valid(gear) or player.receipt(gear,book,0)!=(0,()):
                    continue
                a = player.fight(direct,gear)
                require(len(a)==750 and min(a)>0,"Invalid primary trial")
                rows.append(dict(id=option.base,**paired(base,a,1),sha=digest(a),dps=mean(a)))
            require(len(rows)==count and any(r["id"]==old and r["sha"]==digest(base) for r in rows)
                    and max(rows,key=lambda r:r["dps"])["id"]==winner,"Changed rogue pool")
            (folder/(key+".json")).write_text(json.dumps(rows,indent=2)+"\n")


def capture(folder,revision):
    for key,(index,zone,old,winner,count) in CASES.items():
        job = run(body(key))
        best = job["bestDps"]
        check(best,job)
        swap, = best["changes"]
        require(swap["item"]=={"id":winner} and swap["oldItem"]=={"id":old} and job["revision"]==revision
                and job["domainExhausted"] and job["visited"]==int(job["domainSize"])==count+1
                and job["scored"]==count and job["simulationFights"]==750*count
                and job["slots"]==[index] and job["locations"]==[zone],"Incomplete axe pool")
        data = {k:job[k] for k in FIELDS+("visited","domainSize","effectRevision") if k in job}
        (folder/(key+".json")).write_text(json.dumps(dict(data,foreignGuestHTTP=404),indent=2)+"\n")
        print(key,winner,best["gain"],flush=True)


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
