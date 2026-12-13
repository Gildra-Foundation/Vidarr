"""Reconcile live picker results, independent WoWSims enumeration and native measurements."""
import argparse
import json
from pathlib import Path

from native_loot import compare
from verify_dev_gear import require
from verify_loksey_reference import inputs
from verify_loksey_search import CASES
from variants import MarketCatalog

PREVIOUS = "604d3d6595367fec8f2c4763d1a6faa69c569249"


def reconcile(folder, database, bundle, revision):
    catalog = MarketCatalog.load(database)
    reference = json.loads((folder/"reference.json").read_bytes())
    proof = {}
    for spec,target in CASES:
        key = f"{spec}-{target}"
        old = json.loads((folder/"before"/(key+".json")).read_bytes())
        case = reference["cases"][key]
        base, loksey, doan = case["rows"]
        winner = max((loksey,doan),key=lambda r:r["dps"])
        best = old["bestDps"]
        change, = best["changes"]
        require(old["revision"]==PREVIOUS and old["native"]=={"unsupported":True}
                and old["engineRevision"]==reference["reference"] and old["source"]=="loot"
                and old["budgetCopper"]==0 and old["slots"]==[16] and old["domainExhausted"]
                and old["scored"]==old["visited"]==int(old["domainSize"])==3 and old["simulationFights"]==2250
                and old["locations"]==["scarlet-monastery"] and old["mode"]=="full","Wrong search domain")
        require(change["slot"]=="Ranged" and change["oldItem"]=={} and change["acquisition"]=="loot"
                and change["item"]=={"id":winner["id"]} and case["winner"]==winner["id"]==(274292 if target==1 else 274293)
                and [(s["npcId"],s["location"]) for s in change["sources"]]==[
                    (3974 if target==1 else 6487,"scarlet-monastery")]
                and abs(old["baselineDps"]-base["dps"])<1e-8 and abs(best["dps"]-winner["dps"])<1e-8
                and abs(best["gain"]-winner["dpsPerUnit"])<1e-8
                and abs(best["gainStandardError"]-winner["standardError"])<1e-8,"Wrong primary result")
        player,book = inputs(spec,target,catalog)
        try:
            native = compare(bundle,spec,player,book,[change],winner=best,slots=[16],verify=True)
        except ValueError as exc:
            if target!=3 or str(exc)!="Unverified native placement":
                raise
            native = {"unsupported":True}
        if target==1:
            require(native["changes"]=={"ranged":274292} and native["bonusActive"] and native["targetType"]==1
                    and native["gain"]>0 and native["preset"]==spec,"Wrong native result")
        else:
            require(native=={"unsupported":True},"Unexpected Doan result")
        if revision:
            now = json.loads((folder/"after"/(key+".json")).read_bytes())
            require(revision!=PREVIOUS and now==old | {"revision":revision,"native":native},"Changed DEV results")
        proof[key] = native
        print(key,case["winner"],best["gain"],native.get("gain"),flush=True)
    (folder/("replay.json" if revision else "preview.json")).write_text(json.dumps(proof,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--revision")
    reconcile(**vars(parser.parse_args()))
