"""Reconcile the five legal drops and both creature types with live guest searches."""
import argparse
import json
from pathlib import Path

from native_dire_offhand import SPEC
from native_loot import compare
from variants import MarketCatalog
from verify_dagger_search import CASES, body
from verify_dev_gear import require
from verify_ironweave_ranking import inputs

OLD = "3eefaebe94b585674ae083ced4f8a3f109fd388c"


def verify(database,bundle,folder,revision):
    catalog = MarketCatalog.load(database)
    reference = json.loads((folder/"complete.json").read_bytes())
    proof = {}
    for key in CASES:
        player,book = inputs(key,catalog,body)
        old = json.loads((folder/"before"/(key+".json")).read_bytes())
        case = reference["cases"][key]
        best = old["bestDps"]
        change, = best["changes"]
        top = max(case["rows"],key=lambda r:r["dps"])
        require(old["revision"]==OLD and old["engineRevision"]==reference["reference"]
                and old["native"]=={"unsupported":True} and old["domainExhausted"]
                and old["visited"]==int(old["domainSize"])==7 and old["scored"]==6 and old["simulationFights"]==4500
                and old["locations"]==["dire-maul"] and old["slots"]==[15] and old["budgetCopper"]==0
                and old["source"]=="loot" and old["mode"]=="full","Wrong domain")
        require(top["id"]==case["winner"]==18310 and top["npcs"]==[11492] and change["item"]=={"id":18310}
                and change["slot"]=="OffHand" and change["oldItem"]=={} and change["acquisition"]=="loot"
                and abs(old["baselineDps"]-case["baseline"])<1e-8 and abs(top["dps"]-best["dps"])<1e-8
                and abs(top["dpsPerUnit"]-best["gain"])<1e-8
                and abs(top["standardError"]-best["gainStandardError"])<1e-8,"Wrong primary result")
        native = compare(bundle,SPEC,player,book,[change],winner=best,slots=[15],verify=True)
        require(native["bonusActive"]==(key=="elemental") and native["targetType"]==(4 if key=="elemental" else 3),
                "Incorrect creature bonus")
        proof[key] = dict(winner=18310,gain=best["gain"],native=native)
        print(key,best["gain"],native["gain"],flush=True)
        if revision:
            live = json.loads((folder/"after"/(key+".json")).read_bytes())
            require(revision!=OLD and live==old | dict(revision=revision,native=native),"Different live results")
        if key=="hunter":
            for ident in (18392,18463,18462,18347):
                swap = dict(slot="OffHand",item={"id":ident})
                result = compare(bundle,SPEC,player,book,[swap],empty=True,verify=True)
                require(result["changes"]=={"off_hand":ident} and result["iterations"]==750 and
                        result.get("unmodeledUtilitySpell")== (1302345 if ident==18463 else None),"Wrong swap")
                proof[str(ident)] = result
                print(ident,result["gain"],flush=True)
    require(proof["elemental"]["native"]["gain"]>proof["hunter"]["native"]["gain"],"Inactive bonus")
    (folder/("replay.json" if revision else "preview.json")).write_text(json.dumps(proof,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--revision")
    verify(**vars(parser.parse_args()))
