"""Measure both drops directly in WoWSims, disabling and restoring just the beast effect."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from statistics import mean
import os
from unittest.mock import patch

from auctions import Buyouts
from calibrate import digest, paired
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import import_request
from player_gear import PlayerGear
from reference_calibrate import Reference, perturb
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require
from verify_loksey_search import CASES, body


def inputs(spec, target, catalog):
    request = import_request(body(spec,target)["profile"])
    request["simOptions"] = dict(iterations=750, randomSeed="3241701", useLabeledRands=True)
    player = PlayerGear(request,catalog)
    book = Buyouts([])
    add_drops(book,["scarlet-monastery"],player.faction)
    return player,book


def measure(database, reference, report):
    require((reference/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Different WoWSims")
    catalog = MarketCatalog.load(database)
    results = {}
    with (Reference(reference/"score") as direct,
          patch.dict(os.environ, WOWSIMS_CONTROL_ITEM="274292"),
          Reference(reference/"score-no-mob") as off):
        for spec,target in CASES:
            player,book = inputs(spec,target,catalog)
            possible = {v.base for v in book.drops if 16 in player.eligible_slots(catalog.items[v.base])}
            require(possible=={274292,274293} and not player.original[16].base,"Changed loot or baseline")
            rows = []
            for ident in [0,*sorted(possible)]:
                p = deepcopy(player.request)
                p["raid"]["parties"][0]["players"][0]["equipment"]["items"][16] = {"id":ident} if ident else {}
                trial = PlayerGear(p,catalog)
                require(trial.valid(trial.original) and player.receipt(trial.original,book,0)==(0,()),"Invalid placement")
                scores = direct.score(p)
                require(len(scores)==750 and min(scores)>0,"Invalid scores")
                if not ident:
                    base = scores
                row = dict(id=ident, samples=digest(scores), dps=mean(scores), **paired(base,scores,1))
                if ident==274292:
                    removed = off.score(p)
                    restored = off.score(perturb(perturb(p,14,9),15,9)) if target==1 else removed
                    require(scores==restored and (scores!=removed)==(target==1),"Unexpected beast contribution")
                    row.update(removed=digest(removed),restored=digest(restored),bonus=paired(removed,scores,1))
                rows.append(row)
                print(spec,target,ident,row["dpsPerUnit"],row.get("bonus",{}).get("dpsPerUnit"),flush=True)
            best = max((r for r in rows if r["dpsPerUnit"]>1.96*r["standardError"]),key=lambda r:r["dps"])
            results[f"{spec}-{target}"] = dict(rows=rows,winner=best["id"])
    report.write_text(json.dumps(dict(reference=WOWSIMS,catalog=CATALOG_SHA256,cases=results),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","reference","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
