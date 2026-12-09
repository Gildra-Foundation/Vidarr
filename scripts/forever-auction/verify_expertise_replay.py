"""Reconcile live winners and separately replay the two non-winning native candidates."""
import argparse
import json
from pathlib import Path

from auctions import Buyouts
from loot_sources import add_drops
from market_jobs import import_request
from native_loot import compare
from player_gear import PlayerGear
from variants import MarketCatalog
from verify_dev_gear import require
from verify_expertise_search import body


def verify(database,bundle,folder,revision):
    catalog = MarketCatalog.load(database)
    reference = json.loads((folder/"rank.json").read_bytes())
    proof = {}
    for key,zone,ident in (("before","blackmaw-hold",280059),("spire","blackrock-spire",13163)):
        job = json.loads((folder/(key+".json")).read_bytes())
        case = reference["zones"][zone]
        win = job["bestDps"]
        change, = win["changes"]
        best, = [r for r in case["rows"] if r["id"]==case["winner"]]
        require(job["revision"]=="1baa0298ad91aa1d3be9b8e014c8be3cd978f1c4"
                and job["engineRevision"]==reference["reference"] and job["locations"]==[zone]
                and job["slots"]==[14] and job["domainExhausted"] and job["source"]=="loot"
                and job["visited"]==int(job["domainSize"])==job["scored"]==len(case["rows"])+1
                and job["simulationFights"]==750*job["scored"] and change["item"]=={"id":best["id"]}
                and change["oldItem"]=={"id":6220} and change["slot"]=="MainHand"
                and sorted(s["npcId"] for s in change["sources"])==best["npcs"]
                and abs(job["baselineDps"]-reference["baseline"])<1e-8
                and abs(best["dpsPerUnit"]-win["gain"])<1e-8 and abs(best["dps"]-win["dps"])<1e-8
                and abs(best["standardError"]-win["gainStandardError"])<1e-8,"Wrong winner or sample")
        if revision:
            live = json.loads((folder/(key+"-after.json")).read_bytes())
            require(revision!=job["revision"] and live==job | dict(revision=revision),"Changed live results")
        player = PlayerGear(import_request(body(zone)["profile"]),catalog)
        book = Buyouts([])
        add_drops(book,[zone],player.faction)
        swap = dict(slot="MainHand",item={"id":ident})
        native = compare(bundle,"hunter-marksmanship",player,book,[swap],verify=True)
        require(native["changes"]=={"main_hand":ident} and not native["emptySlots"],"Wrong native slot")
        proof[zone] = native
        print(zone,ident,best["id"],native["gain"],flush=True)
    (folder/("replay.json" if revision else "preview.json")).write_text(json.dumps(proof,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--revision")
    verify(**vars(parser.parse_args()))
