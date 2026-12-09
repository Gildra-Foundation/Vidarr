"""Cross the hunter's ranged hit bonus with the two-piece Devilsaur threshold."""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
from unittest.mock import patch

from calibrate import digest, paired
from inventory import WOWSIMS
from market_jobs import demos
from player_gear import PlayerGear
from reference_calibrate import Reference
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require
from verify_utility import primary


def restore(request,points):
    # WoWSims represents ranged hit as a total including the physical share.
    # Spell 460230 adds two points to physical and spell hit.
    trial = deepcopy(request)
    bonus = trial["raid"]["parties"][0]["players"][0].setdefault("bonusStats",{})
    # NewCharacter only decodes percent bonuses when the raw stat slice exists.
    if not bonus.get("stats"):
        bonus["stats"] = [0]*39
    stats = bonus.setdefault("pseudoStats",[])
    stats.extend([0]*(40-len(stats)))
    for index in (12,13,24):
        stats[index] += points
    return trial


def measure(database,reference,report,iterations):
    catalog = MarketCatalog.load(database)
    require((reference/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Different WoWSims")
    player = PlayerGear(demos()["hunter-marksmanship"],catalog)
    require([player.original[k].base for k in (6,8)]==[15063,15062] and
            all(catalog.items[i]["setId"]==143 for i in (15062,15063)),"Missing Devilsaur pair")
    rows = []
    with (Reference(reference/"score-skill") as full,
          patch.dict(os.environ,WOWSIMS_CONTROL_SET="143"),
          Reference(reference/"score-skill-no-pair") as off):
        for slot,item in ((7,22207),(8,17754)):
            trials = {}
            for modifier in (False,True):
                request = primary(player,slot,item)
                request["simOptions"]["iterations"] = iterations
                if not modifier:
                    request["raid"]["parties"][0]["players"][0]["equipment"]["items"][slot]["id"] += 81000000
                natural = full.score(request)
                disabled = off.score(request)
                restored = off.score(restore(request,2))
                require(all(len(s)==iterations and min(s)>0 for s in (natural,disabled,restored)),
                        "Incomplete control")
                require(natural==(restored if slot==7 else disabled),"Wrong two-piece contribution")
                trials[modifier] = dict(natural=natural,disabled=disabled,restored=restored)
            deltas = {key:paired(trials[False][key],trials[True][key],1) for key in trials[True]}
            require(deltas["disabled"]["dpsPerUnit"]>0 and deltas["restored"]["identicalFights"]==iterations,
                    "No demonstrated dependence on the two-piece bonus")
            rows.append(dict(item=item,slot=slot,keepsPair=slot==7,deltas=deltas,
                             scores={str(int(k)):{name:digest(seq) for name,seq in v.items()} for k,v in trials.items()}))
            print(item,{k:r["dpsPerUnit"] for k,r in deltas.items()},flush=True)
    report.write_text(json.dumps(dict(reference=WOWSIMS,catalog=CATALOG_SHA256,iterations=iterations,
                                      setId=143,spell=460230,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","reference","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--iterations",type=int,choices=(96,750),default=750)
    measure(**vars(parser.parse_args()))
