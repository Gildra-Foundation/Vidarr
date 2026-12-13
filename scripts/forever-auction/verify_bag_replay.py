"""Enumerate legal bag ring controls independently of the optimizer and its payment logic."""
import argparse
from itertools import product
import json
from math import isclose, sqrt
from pathlib import Path
from statistics import mean, stdev

from market_jobs import demos, import_request
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require


def verify(bundle,database,out):
    controls=json.loads((out/"forever-bag-copies.json").read_bytes())
    catalog=MarketCatalog.load(database)
    require(not catalog.items[19147].get("unique") and catalog.items[11118]["unique"],"Changed uniqueness rule")
    request=import_request(demos()["mage-fire"])
    request["simOptions"]=dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
    player=request["raid"]["parties"][0]["players"][0]
    player.update(name="Control")
    gear=player["equipment"]["items"]
    proof=[]
    with Reference(bundle/"score") as engine:
        gear[10:12]=[{},{}]
        baseline=engine.score(request)
        for job in controls:
            ring=job["items"][0]["id"]
            candidates=[{}]
            if ring==19147:
                candidates.append({"id":ring})
            else:
                candidates.extend(dict(id=11118,randomSuffix=s) for s in (13089,13093))
            rows=[]
            distinct={}
            for a,b in product(candidates,repeat=2):
                if a and b and (ring==11118 or len(job["items"])==1):
                    continue
                gear[10:12]=[a,b]
                scores=engine.score(request) if a or b else baseline
                # Neither ring has a positional effect. Prove the equivalence
                # of mirrored placements on every fight before crediting reuse.
                pair=tuple(sorted(json.dumps(item,sort_keys=True) for item in (a,b)))
                require(distinct.setdefault(pair,scores)==scores,"Slot ordering changed the combat stream")
                delta=[x-y for x,y in zip(scores,baseline,strict=True)]
                require(len(delta)==750,"Missing direct samples")
                rows.append(dict(rings=[a,b],dps=mean(scores),gain=mean(delta),error=stdev(delta)/sqrt(750)))
            w=job["bestDps"]
            actual=[{},{}]
            for change in w["changes"]:
                actual[("Finger1","Finger2").index(change["slot"])]=change["item"]
            selected,=[r for r in rows if r["rings"]==actual]
            require(job["scored"]==len(rows) and job["simulationFights"]==750*len(distinct)
                    and selected["dps"]==max(r["dps"] for r in rows)
                    and all(isclose(x,y,abs_tol=1e-8,rel_tol=0) for x,y in (
                        (mean(baseline),job["baselineDps"]),(selected["dps"],w["dps"]),
                        (selected["gain"],w["gain"]),(selected["error"],w["gainStandardError"]))),
                    "DEV result did not reproduce on the legal ring domain")
            proof.append(dict(rows=rows,chosen=actual,samples=750,distinct=len(distinct),mirrorsEqual=True))
    (out/"forever-bag-replay.json").write_text(json.dumps(proof,indent=2)+"\n")
    print("PASS",sum(len(p["rows"]) for p in proof),"legal ring combinations")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("bundle","database","out"):
        parser.add_argument("--"+name,required=True,type=Path)
    verify(**vars(parser.parse_args()))
