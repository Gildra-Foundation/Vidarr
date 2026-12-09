"""Estimate warrior expertise sensitivity across independent labelled random streams."""
import argparse
import json
from pathlib import Path

from calibrate import digest, paired
from inventory import WOWSIMS
from reference_calibrate import Reference, perturb
from variants import MarketCatalog
from verify_dev_gear import require
from verify_expertise import RATING, trials

SEEDS = (3241701, 12092026, 943371, 7701349, 5832973, 8127731, 2164117, 9165211)


def measure(database,bundle,folder,ident):
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Unexpected WoWSims")
    (_,_,amount,slot,_,q), = [r for r in trials(MarketCatalog.load(database)) if r[:2]==("warrior-fury",ident)]
    left,right,rows = [],[],[]
    folder.mkdir(exist_ok=True,parents=True)
    with Reference(bundle/"score") as scorer:
        for seed in SEEDS:
            q["simOptions"]["randomSeed"] = str(seed)
            full = scorer.score(q)
            removed = scorer.score(perturb(q,RATING,-amount,slot))
            require(len(full)==len(removed)==750 and min(full+removed)>0,"Invalid samples")
            left.extend(removed)
            right.extend(full)
            rows.append(dict(seed=seed,full=digest(full),removed=digest(removed),**paired(removed,full,1)))
            print(ident,seed,rows[-1]["dpsPerUnit"],flush=True)
    result = dict(id=ident,reference=WOWSIMS,amount=amount,samples=len(left),rows=rows,**paired(left,right,1))
    (folder/f"{ident}.json").write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--ident",required=True,type=int,choices=(18392,13163,280059))
    measure(**vars(parser.parse_args()))
