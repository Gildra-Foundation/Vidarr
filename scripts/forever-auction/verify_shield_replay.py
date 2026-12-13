"""Verify held main hands, rejected duplicates and exact off-hand comparisons."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from market_search import domains
from native_conditional_events import CLAW
from native_loot import compare
from variants import MarketCatalog
from verify_dev_gear import check, require
from verify_ironweave_ranking import inputs
from verify_shield_search import CASES, TARGETS, body

PREVIOUS = "fbfd10aa19830995e025ab85d5ded55088104812"


def verify(database,bundle,folder,revision):
    catalog = MarketCatalog.load(database)
    reference = json.loads((folder/"complete.json").read_bytes())
    proof = {}
    for key,(spec,slot,zone,count) in CASES.items():
        i = TARGETS[key]
        player,book = inputs(key,catalog,body)
        case = reference["cases"][key]
        top = max(case["rows"],key=lambda r:r["dps"])
        old = json.loads((folder/"before"/(key+".json")).read_bytes())
        best = old["bestDps"]
        check(best,old)
        change, = best["changes"]
        require(old["revision"]==PREVIOUS and old["engineRevision"]==reference["reference"]
                and old["domainExhausted"] and old["visited"]==int(old["domainSize"])==count+1
                and old["scored"]==count==1+len(case["rows"]) and old["simulationFights"]==750*count
                and old["locations"]==[zone] and old["slots"]==[slot] and old["budgetCopper"]==0
                and old["source"]=="loot" and old["mode"]=="full","Wrong search domain")
        require(change["slot"]=="OffHand" and change["oldItem"]=={} and change["item"]=={"id":top["id"]}
                and case["winner"]==top["id"]!=i and change["acquisition"]=="loot"
                and sorted(s["npcId"] for s in change["sources"])==top["npcs"]
                and abs(old["baselineDps"]-case["baseline"])<1e-8 and abs(best["dps"]-top["dps"])<1e-8
                and abs(best["gain"]-top["dpsPerUnit"])<1e-8
                and abs(best["gainStandardError"]-top["standardError"])<1e-8,"Wrong off-hand ranking")
        choices = domains(player,book,[slot],0)[slot]
        rejected = [v.base for v in choices if not player.valid(player.original[:slot]+(v,)+player.original[slot+1:])]
        require(rejected==[player.original[14].base] and i in {v["id"] for v in case["rows"]},"Wrong duplicate")
        swap = dict(slot="OffHand",item={"id":i})
        native = compare(bundle,spec,player,book,[swap],empty=True,verify=True)
        require(native["iterations"]==750 and native["changes"]=={"off_hand":i} and native["emptySlots"]==["off_hand"]
                and native["noMeleeAttacks" if i==CLAW else "noIncomingMelee"],"Invalid secondary scope")
        for mode in ("tank","swing"):
            altered = deepcopy(player.request)
            if mode=="tank":
                altered["raid"]["tanks"] = [dict(type="Player",index=0)]
            else:
                altered["encounter"]["targets"][0].update(minBaseDamage=90,swingSpeed=2)
            try:
                compare(bundle,spec,type(player)(altered,catalog),book,[swap],empty=True)
            except ValueError as exc:
                require(str(exc)=="Unverified incoming melee","Unexpected rejection")
            else:
                raise ValueError("Unverified target accepted")
        if revision:
            now = json.loads((folder/"after"/(key+".json")).read_bytes())
            require(revision!=PREVIOUS and now==old | dict(revision=revision),"Search changed")
        proof[key] = dict(winner=top["id"],gain=best["gain"],native=native,count=count,duplicate=rejected[0])
        print(key,top["id"],native["gain"],flush=True)
    (folder/("replay.json" if revision else "preview.json")).write_text(json.dumps(proof,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--revision")
    verify(**vars(parser.parse_args()))
