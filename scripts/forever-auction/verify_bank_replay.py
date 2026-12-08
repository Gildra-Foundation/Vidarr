"""Recompute every legal arrangement of the four physical items from the controlled Lua export."""
import argparse
from collections import Counter
from itertools import product
import json
from math import sqrt
from pathlib import Path
from statistics import mean,stdev

from market_jobs import demos,import_request
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require


def verify(database,bundle,out):
    evidence=json.loads((out/"forever-bank-format.json").read_bytes())
    data=evidence["export"]
    require(evidence["controlledClient"] and not evidence["personalExport"],"Expected controlled bank export")
    catalog=MarketCatalog.load(database)
    require(not catalog.items[19147].get("unique") and catalog.items[11118]["unique"],"Changed uniqueness rule")
    stock=Counter((r["id"],r["randomSuffix"]) for r in data["bags"]+data["bank"])
    require(stock=={(19147,0):2,(11118,13089):1,(11118,13093):1},"Unexpected stock")
    request=import_request(demos()["mage-fire"])
    player=request["raid"]["parties"][0]["players"][0]
    player["name"]=data["name"]
    gear=player["equipment"]["items"]
    gear[10:12]=[{},{}]
    request["simOptions"]=dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
    rows=[]
    samples={}
    empty=(0,0)
    with Reference(bundle/"score") as engine:
        before=engine.score(request)
        for pair in product([empty,*stock],repeat=2):
            if (Counter(v for v in pair if v!=empty)-stock or all(v[0]==11118 for v in pair)):
                continue
            rings=[({"id":i,"randomSuffix":s} if s else {"id":i} if i else {}) for i,s in pair]
            gear[10:12]=rings
            scores=engine.score(request) if any(rings) else before
            require(samples.setdefault(tuple(sorted(pair)),scores)==scores,"Order changed the combat stream")
            delta=[a-b for a,b in zip(scores,before,strict=True)]
            require(len(delta)==750,"Missing direct samples")
            rows.append(dict(rings=rings,dps=mean(scores),gain=mean(delta),error=stdev(delta)/sqrt(750)))
    require(len(rows)==12 and len(samples)==7,"Incomplete search")
    proof=dict(baseline=mean(before),rows=rows,distinct=len(samples),samples=750,mirrorsEqual=True)
    (out/"forever-bank-replay.json").write_text(json.dumps(proof,indent=2)+"\n")
    print("PASS 12 legal positions, 7 distinct combat streams",max(rows,key=lambda r:r["dps"]))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","out"):
        parser.add_argument("--"+name,type=Path,required=True)
    verify(**vars(parser.parse_args()))
