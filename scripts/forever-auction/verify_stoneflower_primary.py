"""Measure armor and health independently on every compatible staff control."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess

from calibrate import digest
from inventory import WOWSIMS
from market_jobs import import_request
from native_armor import ARMOR, BONUS
from player_gear import PlayerGear
from reference_calibrate import Reference, perturb
from variants import CATALOG_SHA256, MarketCatalog
from verify_bonus_armor import read_stats
from verify_dev_gear import require
from verify_native_drops import controls
from verify_stoneflower_search import CASES


def measure(database,bundle,reference,health,report):
    for path in (reference,health):
        require((path/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Different WoWSims")
    catalog = MarketCatalog.load(database)
    item = catalog.items[18353]
    scaling = item["scalingOptions"]["0"]
    require(scaling["hp5"]==18 and scaling["stats"][str(BONUS)]==110,"Changed staff")
    rows,excluded = [],{}
    with (subprocess.Popen([reference/"stats"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as stats,
          subprocess.Popen([health/"score-health"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as probe,
          Reference(reference/"score") as direct):
        for spec,(_,_,gear,player) in controls(bundle,catalog):
            if spec.endswith("-orc-control"):
                continue
            if 14 not in player.eligible_slots(item):
                excluded[spec]="ineligible"
                continue
            if gear.get("off_hand") or player.original[15].base:
                excluded[spec]="off_hand"
                continue
            q = import_request(deepcopy(player.request))
            q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            q["raid"]["parties"][0]["players"][0]["equipment"]["items"][14] = {"id":18353}
            equipped = PlayerGear(q,catalog)
            require(equipped.valid(equipped.original),"Illegal staff placement")
            stripped = perturb(q,BONUS,-110,14)
            converted = perturb(stripped,ARMOR,110)
            a,b,c = [read_stats(stats,x) for x in (q,stripped,converted)]
            delta = a[ARMOR]-b[ARMOR]
            require(a[BONUS]>b[BONUS] and c[ARMOR]>b[ARMOR] and delta in (0,c[ARMOR]-b[ARMOR]),
                    "Unexplained armor delta")
            probe.stdin.write(json.dumps(q)+"\n")
            probe.stdin.flush()
            observed = json.loads(probe.stdout.readline())
            scores = direct.score(q)
            require(observed["starts"]==len(scores)==750 and observed["losses"]>=0 and min(scores)>0
                    and observed["scores"]==scores==direct.score(stripped),"Changed health or armor replay")
            rows.append(dict(spec=spec,id=18353,slot="main_hand",item=digest(item),bonusDelta=delta,
                             armorDelta=c[ARMOR]-b[ARMOR],starts=observed["starts"],losses=observed["losses"],
                             scores=digest(scores)))
            print(spec,delta,observed["losses"],flush=True)
        probe.stdin.close()
        stats.stdin.close()
    require(probe.returncode==stats.returncode==0 and len(excluded)==5 and
            {r["spec"] for r in rows}=={v[0] for v in CASES.values()},"Incomplete controls")
    report.write_text(json.dumps(dict(reference=WOWSIMS,catalog=CATALOG_SHA256,rows=rows,excluded=excluded),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","reference","health","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
