"""Reproduce the solo robe across areas and the Uldaman helmet on a Horde warrior."""
import argparse
import json
from pathlib import Path

from calibrate import digest
from market_jobs import demos
from native_hand_controls import ORC
from native_sets import isolated
from native_violet import HELM, ROBE, HASHES, SPELLS, project
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls
from verify_stationary import run
from verify_utility import primary


def areas(database,bundle,reference,folder):
    catalog = MarketCatalog.load(database)
    rows = []
    with Reference(reference/"score") as direct:
        for spec,(_,_,_,pl) in controls(bundle,catalog):
            if spec not in demos():
                continue
            q = primary(pl,4,ROBE)
            q["simOptions"]["iterations"] = 750
            gear = q["raid"]["parties"][0]["players"][0]["equipment"]["items"]
            isolated(catalog,ROBE,[r.get("id",0) for r in gear])
            scores = []
            for area in ([],[1],[10]):
                q["encounter"]["areaTypes"] = area
                values = direct.score(q)
                require(len(values)==750 and min(values)>0,"Bad area sample")
                scores.append([area,digest(values)])
            require(len({x[1] for x in scores})==1,"Area interaction")
            rows.append([spec,scores])
    (folder/"areas.json").write_text(json.dumps(rows,indent=2))


def export(folder):
    samples = dict(json.loads((folder/"areas.json").read_bytes()))
    require(set(samples)==set(demos()),"Missing area profiles")
    rows = []
    meta = None
    for spec in sorted([*demos(),ORC]):
        data = json.loads((folder/(spec+".json")).read_bytes())
        require(not data.pop("skipped"),"Missing profile")
        r, = data.pop("rows")
        require(meta is None or meta==data,"Different builds")
        meta = data
        i = HELM if spec==ORC else ROBE
        require(r["spec"]==spec and r["id"]==i and r["effects"]==SPELLS[i] and r["item"]==HASHES[i]
                and r["samples"]==r["nativeSamples"]==750 and r["primary"]==r["stripped"]
                and r["after"]==r["diagnostic"]==r["injected"],"Different stationary scores")
        if i==ROBE:
            require(samples[spec]==[[a,r["primary"]] for a in ([],[1],[10])],"Area mismatch")
        rows.append([spec,i,r["slot"],r["row"],r["trial"],r["after"]])
    (folder/"native-violet.json").write_text(json.dumps(dict(**meta,rows=sorted(rows)),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","reference","probe","folder"):
        parser.add_argument("--"+key,type=Path,required=True)
    args = parser.parse_args()
    args.folder.mkdir(parents=True,exist_ok=True)
    for spec in sorted([*demos(),ORC]):
        i,slot = (HELM,"head") if spec==ORC else (ROBE,"chest")
        run(args.database,args.bundle,args.reference,args.probe,args.folder/(spec+".json"),[spec],
            effects={i:SPELLS[i]},convert=project,vacant={spec:slot})
    areas(args.database,args.bundle,args.reference,args.folder)
    export(args.folder)
