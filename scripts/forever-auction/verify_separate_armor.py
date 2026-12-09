"""Measure bonus armor kept separate from ordinary armor on five Forever profiles."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess

from calibrate import digest
from inventory import WOWSIMS
from loot_sources import locations
from market_jobs import demos, import_request
from native_armor import verified_stats
from native_loot import NATIVE_SLOTS
from player_gear import PlayerGear
from reference_calibrate import Reference, perturb
from variants import CATALOG_SHA256, MarketCatalog
from verify_bonus_armor import read_stats
from verify_dev_gear import require

SPECS = {"hunter-marksmanship","rogue-combat","mage-fire","priest-shadow","warlock-destruction"}
ARMOR, BONUS = 27,28


def verify(database,bundle,report):
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Different WoWSims build")
    catalog = MarketCatalog.load(database)
    ids = {x["id"] for z in locations().values() for x in z["drops"]}
    rows = []
    with (subprocess.Popen([bundle/"stats"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc,
          Reference(bundle/"score") as direct):
        for spec in sorted(SPECS):
            request = import_request(deepcopy(demos()[spec]))
            player = PlayerGear(request,catalog)
            for ident in sorted(ids):
                item = catalog.items[ident]
                if not 1<=item["type"]<=12:
                    continue
                amount = item["scalingOptions"]["0"].get("stats",{}).get(str(BONUS))
                if not amount:
                    continue
                for index in player.eligible_slots(item):
                    q = deepcopy(request)
                    q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
                    q["raid"]["parties"][0]["players"][0]["equipment"]["items"][index] = {"id":ident}
                    trial = PlayerGear(q,catalog)
                    if not trial.valid(trial.original):
                        continue
                    slot = NATIVE_SLOTS[index]
                    try:
                        verified_stats({BONUS:amount},"spec",spec,ident,slot)
                    except ValueError as exc:
                        require(str(exc)=="Unverified bonus armor placement","Wrong rejection")
                    else:
                        raise ValueError("Unreviewed conversion")
                    removed = perturb(q,BONUS,-amount,index)
                    ordinary = perturb(removed,ARMOR,amount)
                    a,b,c = [read_stats(proc,s) for s in (q,removed,ordinary)]
                    require(a[BONUS]-b[BONUS]==amount and a[ARMOR]==b[ARMOR]
                            and abs(c[ARMOR]-a[ARMOR]-amount)<1e-8,"Unexpected armor channel")
                    record = dict(spec=spec,id=ident,slot=slot,amount=amount,baseArmor=a[ARMOR],
                                  withoutBonus=b[ARMOR],converted=c[ARMOR],request=digest(q))
                    if spec=="rogue-combat" and ident==18451:
                        scores = [direct.score(s) for s in (q,removed,ordinary)]
                        require(all(len(s)==750 and min(s)>0 for s in scores),"Bad combat samples")
                        require(scores[0]==scores[1]==scores[2],"Belt changed DPS")
                        record.update(fights=list(map(digest,scores)),iterations=750)
                    rows.append(record)
            print(spec,len(rows),flush=True)
        proc.stdin.close()
    require(proc.returncode==0 and len(rows)==86 and len({r["id"] for r in rows})==25
            and {r["spec"] for r in rows}==SPECS
            and sum("fights" in r for r in rows)==1,"Incomplete controls")
    report.write_text(json.dumps(dict(reference=WOWSIMS,catalog=CATALOG_SHA256,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    verify(**vars(parser.parse_args()))
