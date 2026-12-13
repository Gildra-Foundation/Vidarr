"""Exercise an occupied off-hand with a single legal loot alternative on DEV."""
import argparse
import json
from pathlib import Path
from statistics import mean

from auctions import Buyouts
from calibrate import digest, paired
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import import_request
from native_loot import compare
from player_gear import PlayerGear, Worn
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import check, FIELDS, preset, require, run
from verify_skill_search import body


def verify(database,bundle,reference,report):
    catalog = MarketCatalog.load(database)
    request = body(280068)
    request["profile"]["raid"]["parties"][0]["players"][0]["equipment"]["items"][15] = {"id":6220}
    profile = import_request(request["profile"])
    profile["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
    player = PlayerGear(profile,catalog)
    gear = list(player.original)
    gear[15] = Worn(280068)
    book = Buyouts([])
    add_drops(book,request["locations"],player.faction)
    require(player.valid(player.original) and player.valid(gear) and player.receipt(gear,book,0)==(0,())
            and player.original[15]==Worn(6220) and player.original[14]==gear[14],"Illegal swap")
    require((reference/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Different WoWSims")
    print("Validated occupied slot",flush=True)
    job = run(request)
    winner = job["bestDps"]
    check(winner,job)
    change, = winner["changes"]
    require(job["engineRevision"]==WOWSIMS and job["domainExhausted"] and job["scored"]==2
            and job["simulationFights"]==1500 and job["visited"]==int(job["domainSize"])==3
            and change["slot"]=="OffHand" and change["oldItem"]=={"id":6220} and change["item"]=={"id":280068}
            and change["acquisition"]=="loot" and [s["npcId"] for s in change["sources"]]==[247209],"Wrong winning swap")
    preset(job,"rogue-combat","bestDps","native")
    native = compare(bundle,"rogue-combat",player,book,[change],winner=winner,slots=[15],verify=True)
    require(native==job["native"] and not native["emptySlots"],"Different native comparison")
    with Reference(reference/"score") as direct:
        before,after = (player.fight(direct,items) for items in (player.original,gear))
    delta = paired(before,after,1)
    require(len(before)==len(after)==750 and abs(job["baselineDps"]-mean(before))<1e-8
            and abs(winner["dps"]-mean(after))<1e-8 and abs(winner["gain"]-delta["dpsPerUnit"])<1e-8
            and abs(winner["gainStandardError"]-delta["standardError"])<1e-8,"Direct score mismatch")
    data = {k:job[k] for k in FIELDS+("visited","domainSize") if k in job}
    report.write_text(json.dumps(dict(job=data,before=digest(before),after=digest(after),delta=delta),indent=2)+"\n")
    print("PASS",winner["gain"],native["gain"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","reference","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    verify(**vars(parser.parse_args()))
