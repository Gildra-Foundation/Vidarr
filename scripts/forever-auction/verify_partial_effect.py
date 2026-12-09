"""Verify the missing Corruption proc and replay both affected and unaffected guest searches."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from statistics import mean
import subprocess

from auctions import Buyouts
from calibrate import digest, paired
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import demos,import_request
from picker_effects import OUTPUT
from player_gear import PlayerGear,Worn
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import check,require

SOURCE = "sim/common/forever/stat_bonus_procs_auto_gen.go"
SHA = "09cccf34f30a186c69a13c7127d360e6a78528072adcabfd25939dea59f9c4fe"


def verify_source(checkout,catalog):
    raw = subprocess.check_output(["git","-C",checkout,"show",WOWSIMS+":"+SOURCE])
    require(hashlib.sha256(raw).hexdigest()==SHA,"Recheck item proc source")
    lines = raw.decode().splitlines()
    require("1298501" in lines[85] and "14576" in lines[87] and "states no rate" in lines[793]
            and "18656" in lines[795] and "14576" in lines[797]
            and all(line.strip().startswith("//") for line in lines[792:799]),"Changed partial proc")
    registry = json.loads(OUTPUT.read_bytes())
    require(registry["engine"]==WOWSIMS and 14576 not in registry["unverified"] and
            [e["buffId"] for e in catalog.items[14576]["itemEffects"]]==[1298501,18656],"Different item")
    return dict(revision=WOWSIMS,path=SOURCE,sha256=SHA,item=14576,registered=1298501,unmodeled=18656)


def run(database,bundle,checkout,before,report):
    catalog = MarketCatalog.load(database)
    proof = verify_source(checkout,catalog)
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Wrong reference")
    runs = json.loads(before.read_bytes())["runs"]
    rows = []
    with Reference(bundle/"score") as direct:
        for record,old in zip(runs,(14576,0),strict=True):
            job = record["data"]
            best = job["bestDps"]
            check(best,job)
            q = import_request(deepcopy(demos()["rogue-combat"]))
            q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            q["raid"]["parties"][0]["players"][0]["equipment"]["items"][14] = {"id":old} if old else {}
            player = PlayerGear(q,catalog)
            book = Buyouts([])
            add_drops(book,["blackmaw-hold"],player.faction)
            eligible = [v for v in book.drops if 14 in player.eligible_slots(catalog.items[v.base])]
            require(len(eligible)==1 and eligible[0].base==280068 and not eligible[0].suffix,"New loot candidate")
            gear = list(player.original)
            gear[14] = Worn(280068)
            require(player.valid(player.original) and player.valid(gear) and player.receipt(gear,book,0)==(0,()),
                    "Illegal replacement")
            base,trial = (player.fight(direct,g) for g in (player.original,gear))
            delta = paired(base,trial,1)
            swap, = best["changes"]
            require(job["engineRevision"]==WOWSIMS and job["slots"]==[14] and job["scored"]==2
                    and job["simulationFights"]==1500 and job["domainExhausted"]
                    and swap["oldItem"]==({"id":old} if old else {}) and swap["item"]=={"id":280068}
                    and [s["npcId"] for s in swap["sources"]]==[247209]
                    and abs(mean(base)-job["baselineDps"])<1e-8 and abs(mean(trial)-best["dps"])<1e-8
                    and abs(delta["dpsPerUnit"]-best["gain"])<1e-8
                    and abs(delta["standardError"]-best["gainStandardError"])<1e-8,"Different search result")
            rows.append(dict(old=old,base=digest(base),trial=digest(trial),delta=delta))
    report.write_text(json.dumps(dict(source=proof,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","checkout","before","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    run(**vars(parser.parse_args()))
