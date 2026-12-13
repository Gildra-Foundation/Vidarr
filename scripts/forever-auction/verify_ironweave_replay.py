"""Reconcile eight complete DEV searches with exhaustive primary trials and guarded thresholds."""
import argparse
import json
from pathlib import Path

from player_gear import SLOTS,Worn
from set_effects import membership, missing_threshold
from variants import MarketCatalog
from verify_dev_gear import check, require
from verify_ironweave_ranking import inputs
from verify_ironweave_search import CASES

PREVIOUS = "2c1991eef61277d224f5e2617700118cb1a964a9"


def verify(database,folder,revision):
    catalog = MarketCatalog.load(database)
    reference = json.loads((folder/"complete.json").read_bytes())
    proof = {}
    for key,(_,slot,zone,count) in CASES.items():
        old = json.loads((folder/"before"/(key+".json")).read_bytes())
        case = reference["cases"][key]
        best = old["bestDps"]
        check(best,old)
        change, = best["changes"]
        winner, = [r for r in case["rows"] if r["id"]==case["winner"]]
        player,_ = inputs(key,catalog)
        gear = list(player.original)
        gear[slot] = Worn(winner["id"])
        missing = missing_threshold(membership(catalog,player.original),membership(catalog,gear))
        require(missing==(key=="lost4") and not old.get("setEffects"),"Unexpected set transition")
        require(old["revision"]==PREVIOUS and old["engineRevision"]==reference["reference"]
                and old["domainExhausted"] and old["locations"]==[zone] and old["slots"]==[slot]
                and old["source"]=="loot" and old["mode"]=="full" and old["budgetCopper"]==0
                and old["visited"]==int(old["domainSize"])==old["scored"]==count==1+len(case["rows"])
                and old["simulationFights"]==750*count,"Wrong domain")
        require(change["slot"]==SLOTS[slot] and change["item"]=={"id":winner["id"]}
                and change["oldItem"]==({"id":22311} if missing else {}) and change["acquisition"]=="loot"
                and sorted(s["npcId"] for s in change["sources"])==winner["npcs"]
                and abs(old["baselineDps"]-case["baseline"])<1e-8 and abs(best["dps"]-winner["dps"])<1e-8
                and abs(best["gain"]-winner["dpsPerUnit"])<1e-8
                and abs(best["gainStandardError"]-winner["standardError"])<1e-8,"Wrong primary result")
        if revision:
            now = json.loads((folder/"after"/(key+".json")).read_bytes())
            effect = now.get("setEffects")
            if missing:
                require(effect and effect.get("bestDps")=={"unavailable":True} and
                        all(v=={"unavailable":True} for v in effect.values()),"Partial set result")
                old["setEffects"] = effect
            require(revision!=PREVIOUS and now==old | dict(revision=revision),"Changed ranking")
        proof[key] = dict(winner=winner["id"],gain=best["gain"],missing=missing,count=count)
        print(key,proof[key])
    (folder/("replay.json" if revision else "preview.json")).write_text(json.dumps(proof,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--revision")
    verify(**vars(parser.parse_args()))
