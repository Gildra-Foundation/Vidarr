"""Measure fear resistance, movement, stuns and slows on stationary DPS benchmarks."""
import argparse
import json
from pathlib import Path

from calibrate import digest
from market_jobs import demos
from native_loot import NATIVE_SLOTS
from native_survival import CONTROL, HASHES, NIGHTSKULKER, project
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls
from verify_stationary import run
from verify_utility import primary


def baseline(database,bundle,reference,folder):
    catalog = MarketCatalog.load(database)
    rows = []
    with Reference(reference/"score") as direct:
        for spec,(_,_,_,player) in controls(bundle,catalog):
            if spec not in demos():
                continue
            for index in (10,11):
                q = primary(player,index,NIGHTSKULKER)
                q["simOptions"].update(iterations=750)
                full = direct.score(q)
                q["raid"]["parties"][0]["players"][0]["equipment"]["items"][index] = {}
                bare = direct.score(q)
                require(len(bare)==750 and full==bare,"Changed ring baseline")
                rows.append([spec,NATIVE_SLOTS[index],digest(full),digest(bare)])
    require(len(rows)==18,"Missing ring placements")
    (folder/"empty.json").write_text(json.dumps(rows,indent=2))


def export(folder):
    empty = json.loads((folder/"empty.json").read_bytes())
    meta = None
    rows = []
    for spec in sorted(demos()):
        profile = json.loads((folder/"profiles"/(spec+".json")).read_bytes())
        info = {k:v for k,v in profile.items() if k not in ("rows","skipped")}
        require(not profile["skipped"] and len(profile["rows"])==8 and (meta is None or meta==info),
                "Missing stationary controls")
        meta = info
        for r in profile["rows"]:
            i,slot = r["id"],r["slot"]
            require(r["spec"]==spec and r["item"]==HASHES[i] and r["effects"]==CONTROL[i] and r["sources"]
                    and r["samples"]==r["nativeSamples"]==750 and r["primary"]==r["stripped"]
                    and r["after"]==r["diagnostic"]==r["injected"],"Different stationary scores")
            if i==NIGHTSKULKER:
                require([spec,slot,r["primary"],r["primary"]] in empty,"Ring changes DPS")
            rows.append([r[k] for k in ("spec","id","slot","item","row","trial","after")])
    require(len({tuple(r[:3]) for r in rows})==72,"Repeated slot")
    (folder/"table.json").write_text(json.dumps(dict(**meta,rows=sorted(rows)),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","probe","reference","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    args = parser.parse_args()
    (args.folder/"profiles").mkdir(parents=True,exist_ok=True)
    for spec in sorted(demos()):
        run(args.database,args.bundle,args.reference,args.probe,args.folder/"profiles"/(spec+".json"),
            [spec],effects=CONTROL,convert=project,statless=(NIGHTSKULKER,))
    baseline(args.database,args.bundle,args.reference,args.folder)
    export(args.folder)
