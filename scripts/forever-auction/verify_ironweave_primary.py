"""Measure standalone Ironweave bonus armor separately from the ordinary armor field."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess

from calibrate import digest
from inventory import WOWSIMS
from market_jobs import demos, import_request
from native_armor import ARMOR, BONUS
from native_loot import NATIVE_SLOTS
from native_sets import isolated
from player_gear import PlayerGear
from reference_calibrate import Reference, perturb
from variants import CATALOG_SHA256, MarketCatalog
from verify_bonus_armor import read_stats
from verify_dev_gear import require

ITEMS = {22302:0,22303:8,22311:9,22313:5}
SPECS = {"mage-fire","priest-shadow","warlock-destruction"}


def measure(database,bundle,report):
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Different WoWSims")
    catalog = MarketCatalog.load(database)
    rows = []
    with (subprocess.Popen([bundle/"stats"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc,
          Reference(bundle/"score") as direct, Reference(bundle/"score") as alternate):
        for spec,raw in sorted(demos().items()):
            request = import_request(deepcopy(raw))
            player = PlayerGear(request,catalog)
            for ident,index in ITEMS.items():
                item = catalog.items[ident]
                require(player.eligible_slots(item)==((index,) if spec in SPECS else ()),"Changed eligibility")
                if spec not in SPECS:
                    continue
                q = deepcopy(request)
                q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
                q["raid"]["parties"][0]["players"][0]["equipment"]["items"][index] = {"id":ident}
                equipped = PlayerGear(q,catalog)
                require(equipped.valid(equipped.original) and isolated(catalog,ident,[x.base for x in equipped.original])==520,
                        "Not an isolated piece")
                amount = item["scalingOptions"]["0"]["stats"][str(BONUS)]
                stripped = perturb(q,BONUS,-amount,index)
                converted = perturb(stripped,ARMOR,amount)
                a,b,c = [read_stats(proc,x) for x in (q,stripped,converted)]
                require(a[BONUS]-b[BONUS]==amount and a[ARMOR]==b[ARMOR] and c[ARMOR]-a[ARMOR]==amount,
                        "Different ordinary or bonus armor")
                full = direct.score(q)
                without = alternate.score(stripped)
                require(full==without and min(full)>0 and len(full)==750,"Bonus armor changed fights")
                rows.append(dict(spec=spec,id=ident,slot=NATIVE_SLOTS[index],item=digest(item),rating=amount,
                                 request=digest(q),ordinary=a[ARMOR],without=b[ARMOR],converted=c[ARMOR],
                                 full=digest(full),removed=digest(without)))
                print(spec,ident,amount,flush=True)
        proc.stdin.close()
    require(len(rows)==12 and proc.returncode==0,"Incomplete primary trials")
    report.write_text(json.dumps(dict(reference=WOWSIMS,catalog=CATALOG_SHA256,iterations=750,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
