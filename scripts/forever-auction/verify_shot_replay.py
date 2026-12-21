"""Reconcile all twelve live comparison paths and the three full Uldaman wand searches."""
import argparse
import json
from pathlib import Path

from auctions import Buyouts
from loot_sources import add_drops, locations
from native_loot import compare
from native_shots import measurements, SABER
from variants import MarketCatalog
from verify_dev_gear import check, require
from verify_ironweave_ranking import inputs
from verify_native_drops import controls
from verify_wand_search import body

PREVIOUS = "1d08781f810716e61ee92efef247993301f08a6d"


def verify(database,bundle,folder,revision):
    catalog = MarketCatalog.load(database)
    examples = dict(controls(bundle,catalog))
    cases = json.loads((folder/"complete.json").read_bytes())["cases"]
    results = []
    for spec,i in measurements():
        _,preset,_,player = examples[spec]
        book = Buyouts([])
        zones = [k for k,z in locations().items() if any(d["id"]==i for d in z["drops"])]
        add_drops(book,zones,player.faction)
        slot = "main_hand" if i==SABER else "ranged"
        swap = dict(slot="MainHand" if i==SABER else "Ranged",item={"id":i})
        if i==274425:
            player,book = inputs(spec,catalog,body)
        actual = compare(bundle,spec,player,book,[swap],empty=i!=SABER)
        require(actual["noMeleeAttacks" if i==SABER else "noRangedAttacks"]
                and actual["changes"]=={slot:i} and actual["iterations"]==750
                and actual["emptySlots"]==([] if i==SABER else [slot]),"Unexpected comparison")
        if i==274425:
            old = json.loads((folder/"before"/(spec+".json")).read_bytes())
            case = cases[spec]
            winner, = case["rows"]
            best = old["bestDps"]
            check(best,old)
            change, = best["changes"]
            require(old["native"]=={"unsupported":True} and old["revision"]==PREVIOUS
                    and old["domainExhausted"] and old["scored"]==old["visited"]==int(old["domainSize"])==2
                    and old["simulationFights"]==1500 and old["slots"]==[16] and old["locations"]==["uldaman"]
                    and change["item"]=={"id":i} and change["oldItem"]=={} and winner["id"]==case["winner"]==i
                    and [r["npcId"] for r in change["sources"]]==winner["npcs"]==[7023]
                    and abs(best["gain"]-winner["dpsPerUnit"])<1e-8 and abs(best["dps"]-winner["dps"])<1e-8
                    and abs(best["gainStandardError"]-winner["standardError"])<1e-8,"Wand ranking drift")
            if revision:
                now = json.loads((folder/"after"/(spec+".json")).read_bytes())
                require(now==old | dict(revision=revision,native=actual),"Unexpected DEV result")
        results.append(dict(spec=spec,id=i,race=preset["race"],result=actual))
        print(spec,i,actual["gain"],actual["standardError"],flush=True)
    (folder/("replay.json" if revision else "preview.json")).write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--revision")
    verify(**vars(parser.parse_args()))
