"""Measure all main-hand options in two hunter pools and a caster control."""
import argparse
import json
from statistics import mean
from pathlib import Path

from calibrate import digest, paired
from player_gear import Worn
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import FIELDS, require, run
from verify_ironweave_ranking import inputs, measure
from verify_ironweave_search import capture
from verify_stoneflower_search import body as equipped

CASES = {
    "ripsaw":("hunter-marksmanship",14,"zul-farrak",8),
    "lash":("hunter-marksmanship",14,"maraudon",6),
    "caster":("shaman-elemental",14,"zul-farrak",6),
}
TARGETS = {"ripsaw":9478,"lash":17752,"caster":9478}


def body(key):
    if key=="paired":
        data = body("ripsaw")
        data["profile"]["raid"]["parties"][0]["players"][0]["equipment"]["items"][15] = {"id":18463}
        return data
    spec,_,zone,_ = CASES[key]
    return equipped(spec.split("-")[0]) | dict(locations=[zone])


def locked(folder):
    job = run(body("paired"))
    data = {k:job[k] for k in FIELDS+("visited","domainSize","setEffects") if k in job}
    require(job["domainExhausted"] and job["visited"]==int(job["domainSize"])==9
            and job["scored"]==5 and job["simulationFights"]==3750,"Incomplete locked-offhand search")
    (folder/"paired.json").write_text(json.dumps(data,indent=2)+"\n")


def rank_locked(database,bundle,folder):
    catalog = MarketCatalog.load(database)
    player,book = inputs("paired",catalog,body)
    require(player.original[15].base==18463 and player.original[14].base==6220,"Wrong baseline")
    rejected,rows = [],[]
    with Reference(bundle/"score") as direct:
        base = player.fight(direct,player.original)
        for v,sources in book.drops.items():
            if 14 not in player.eligible_slots(catalog.items[v.base]):
                continue
            gear = list(player.original)
            gear[14] = Worn(v.base,v.suffix)
            if not player.valid(gear):
                require(catalog.items[v.base]["handType"]==4,"Unexpected rejection")
                rejected.append(v.base)
                continue
            require(player.receipt(gear,book,0)==(0,()),"Unexpected receipt")
            scores = player.fight(direct,gear)
            require(len(scores)==len(base)==750 and min(scores+base)>0,"Invalid scores")
            rows.append(dict(id=v.base,npcs=sorted(s["npcId"] for s in sources),samples=digest(scores),
                             dps=mean(scores),**paired(base,scores,1)))
        duplicate = list(player.original)
        duplicate[14] = duplicate[15]
        require(not player.valid(duplicate) or player.receipt(duplicate,book,0) is None,
                "Same copy counted twice")
        require(sorted(rejected)==[9475,9477,18082] and len(rows)==4,"Unexpected locked pool")
        top = max(rows,key=lambda r:r["dps"])
        require(top["id"]==9478 and top["dpsPerUnit"]>1.96*top["standardError"],"Unexpected winner")
    result = dict(rows=rows,winner=top["id"],baseline=mean(base),samples=digest(base),
                  locked=18463,duplicate=18463,rejected=sorted(rejected))
    (folder/"paired.json").write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--database",type=Path)
    parser.add_argument("--bundle",type=Path)
    parser.add_argument("--locked-only",action="store_true")
    args = parser.parse_args()
    if args.locked_only:
        locked(args.folder)
    elif args.database and args.bundle:
        measure(args.database,args.bundle,args.folder/"complete.json",CASES,body,baseline=6220)
        rank_locked(args.database,args.bundle,args.folder)
    elif args.database or args.bundle:
        parser.error("Provide both --database and --bundle for offline measurement")
    else:
        capture(args.folder,CASES,body)
        locked(args.folder)
