"""Check empty slots against blank items and isolate the divergent hunter stat."""
import argparse
import json
from pathlib import Path

from auctions import with_gear
from calibrate import digest, paired, Scorer, SLOTS
from native_loot import catalog_data, NATIVE_SLOTS
from native_stationary import project
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data
from verify_stationary_search import CASES, ITEMS


def run(database,bundle,folder,*,cases=CASES,items=ITEMS,convert=project):
    catalog = MarketCatalog.load(database)
    presets = dict(controls(bundle,catalog))
    preview = json.loads((folder/"preview.json").read_bytes())
    proof = {}
    for key,(spec,index,zone,count) in cases.items():
        engine,p,original,player = presets[spec]
        ident = items[key]
        slot = NATIVE_SLOTS[index]
        p.update(iterations=750,duration=120,seed=3241701)
        row = convert(catalog,ident,engine,spec,slot,original|{slot:ident})
        trial = with_gear(engine,p,original|{slot:row["id"]})
        with (catalog_data(bundle,engine,{ident},[row]) as data,
              neutral_data(data,{row["id"]}) as blank,Scorer(bundle,blank) as probe):
            a = probe.score(engine,with_gear(engine,p,original|{slot:0}))
            b = probe.score(engine,trial)
            require(a["scores"]==b["scores"] and a["stats"]==b["stats"] and len(a["scores"])==750,
                    "Blank item changes baseline")
            proof[key] = dict(empty=digest(a["scores"]),blank=digest(b["scores"]),samples=len(a["scores"]),tests={})
            tests = {"all":row["stats"]}
            if key=="smelting":
                tests.update({k:{k:v} for k,v in row["stats"].items()})
            for name,changes in tests.items():
                scores = probe.score(engine,trial,dict(slot=slot if engine=="paladin" else SLOTS[slot],changes=changes))["scores"]
                delta = paired(a["scores"],scores,1)
                require(len(scores)==750 and min(scores)>0,"Missing native trials")
                if name=="all":
                    native = preview[key]["native"]
                    require(abs(delta["dpsPerUnit"]-native["gain"])<1e-8 and
                            abs(delta["standardError"]-native["standardError"])<1e-8,"Wrong swap")
                proof[key]["tests"][name] = dict(changes=changes,scores=digest(scores),**delta)
                print(key,name,delta["dpsPerUnit"],flush=True)
    (folder/"baseline.json").write_text(json.dumps(proof,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--reactive",action="store_true")
    args = vars(parser.parse_args())
    if args.pop("reactive"):
        import native_reactive
        import verify_reactive_search as reactive
        args.update(cases=reactive.CASES,items=reactive.ITEMS,convert=native_reactive.project)
    run(**args)
