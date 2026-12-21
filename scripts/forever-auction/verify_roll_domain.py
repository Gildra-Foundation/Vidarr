"""Enumerate the 35 Uldaman ring properties without invoking the optimizer."""
import argparse
import json
import math
from pathlib import Path
import statistics

from inventory import WOWSIMS
from market_jobs import demos, import_request
from reference_calibrate import Reference
from variants import MarketCatalog, Variant
from verify_suffix_drops import injected


def evaluate(bundle,database,reports):
    catalog=MarketCatalog.load(database)
    profile=import_request(demos()["mage-fire"])
    profile["simOptions"]=dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
    items=profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    items[10]={}
    rows=[]
    with Reference(bundle/"score") as engine:
        before=engine.score(profile)
        for suffix in sorted(catalog.items[11118]["randomSuffixOptions"]):
            variant=Variant(11118,suffix)
            after=engine.score(injected(profile,10,variant,catalog))
            paired=[a-b for a,b in zip(after,before,strict=True)]
            gain=statistics.mean(paired)
            error=statistics.stdev(paired)/math.sqrt(len(paired))
            rows.append(dict(suffix=suffix,dps=statistics.mean(after),gain=gain,error=error,
                             confirmed=gain>1.96*error))
            if len(rows)%5==0:
                print(len(rows),flush=True)
    winner=min((r for r in rows if r["confirmed"]),key=lambda r:(-r["dps"],r["suffix"]))
    if len(rows)!=35 or len({r["suffix"] for r in rows})!=35:
        raise ValueError("Incomplete Uldaman property set")
    result=dict(engine=WOWSIMS,item=11118,seed=3241701,samples=len(before),baseline=statistics.mean(before),
                otherRing=items[11]["id"],winner=winner["suffix"],rows=rows)
    (reports/"forever-roll-domain.json").write_text(json.dumps(result,indent=2)+"\n")
    print("PASS",winner)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for name in ("database","bundle","reports"):
        parser.add_argument("--"+name,required=True,type=Path)
    evaluate(**vars(parser.parse_args()))
