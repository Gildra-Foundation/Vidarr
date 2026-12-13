"""Reproduce the two restored dungeon routes on DEV and enumerate their single-slot alternatives."""
import argparse
from copy import deepcopy
import json
from math import sqrt,isclose
from pathlib import Path
from statistics import mean,stdev

from loot_sources import locations
from market_jobs import demos,import_request
from player_gear import PlayerGear,SLOTS
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import run,require

CASES=(("mage-fire","stratholme",1,6723,22403),("rogue-combat","blackrock-spire",14,14151,12709))


def profile(spec,slot,old):
    p=deepcopy(demos()[spec])
    p["raid"]["parties"][0]["players"][0]["equipment"]["items"][slot]={"id":old}
    return p


def dev(out):
    rows=[]
    for spec,zone,slot,old,item in CASES:
        job=run(dict(profile=profile(spec,slot,old),source="loot",mode="full",slots=[slot],locations=[zone]))
        require(job["domainExhausted"] and job["mode"]=="full" and not job["randomProperties"],"Incomplete DEV search")
        data={k:job[k] for k in ("engineRevision","revision","baselineDps","bestDps","slots","locations","mode",
                                 "domainExhausted","visited","domainSize","scored","simulationFights","observedRates")}
        rows.append(dict(spec=spec,restored=item,**data))
        print(spec,job["scored"],job["visited"],job["bestDps"]["changes"],flush=True)
    (out/"forever-renamed-dev.json").write_text(json.dumps(rows,indent=2)+"\n")


def replay(database,bundle,out,ui=False):
    cases=(("druid-balance","stratholme",1,6723,22403),("rogue-combat","blackrock-spire",14,12709,12709)) if ui else CASES
    source="forever-renamed-ui.json" if ui else "forever-renamed-dev.json"
    target="forever-renamed-ui-replay.json" if ui else "forever-renamed-replay.json"
    catalog=MarketCatalog.load(database)
    jobs=json.loads((out/source).read_bytes())
    proofs=[]
    with Reference(bundle/"score") as engine:
        for (spec,zone,slot,old,item),job in zip(cases,jobs,strict=True):
            control=import_request(profile(spec,slot,old))
            control["simOptions"]=dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            player=PlayerGear(control,catalog)
            gear=control["raid"]["parties"][0]["players"][0]["equipment"]["items"]
            original=deepcopy(gear)
            baseline=engine.score(control)
            options={d["id"] for d in locations()[zone]["drops"] if slot in player.eligible_slots(catalog.items[d["id"]])
                     and ("alliance" if player.faction==1 else "horde") not in d.get("friendly",[])}
            require(item in options,"Corrected item missing from source")
            choices=[]
            for ident in [old,*sorted(options-{old})]:
                gear[slot]={"id":ident}
                equipped=PlayerGear(control,catalog)
                require(equipped.original[slot].base==ident and all(x==y for i,(x,y) in enumerate(zip(gear,original)) if i!=slot),
                        "A non-selected slot changed")
                scores=baseline if ident==old else engine.score(control)
                delta=[a-b for a,b in zip(scores,baseline,strict=True)]
                require(len(delta)==750,"Incomplete direct combat samples")
                choices.append(dict(id=ident,dps=mean(scores),gain=mean(delta),error=stdev(delta)/sqrt(750)))
            best=max((r for r in choices if r["gain"]>1.96*r["error"]),key=lambda r:r["dps"])
            winner=job["bestDps"]
            change,=winner["changes"]
            require(job["scored"]==len(choices) and job["simulationFights"]==750*len(choices)
                    and change["item"]=={"id":best["id"]} and change["slot"]==SLOTS[slot]
                    and change["oldItem"]=={"id":old} and change["acquisition"]=="loot" and not winner["copper"]
                    and all(isclose(a,b,abs_tol=1e-8,rel_tol=0) for a,b in (
                        (mean(baseline),job["baselineDps"]),(best["dps"],winner["dps"]),(best["gain"],winner["gain"]),
                        (best["error"],winner["gainStandardError"]))),"DEV result differs from independent domain")
            proofs.append(dict(spec=spec,zone=zone,slot=slot,samples=750,rows=choices))
            print(spec,old,item,best,flush=True)
    (out/target).write_text(json.dumps(proofs,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--dev",action="store_true")
    mode.add_argument("--ui",action="store_true")
    parser.add_argument("--database",type=Path)
    parser.add_argument("--bundle",type=Path)
    args=parser.parse_args()
    if args.dev:
        dev(args.out)
    else:
        replay(args.database,args.bundle,args.out,args.ui)
    print("PASS")
