"""Measure skill-dependent item contributions. This does not authorize a stat-only conversion."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from calibrate import digest, paired
from inventory import WOWSIMS
from loot_sources import locations
from native_loot import NATIVE_SLOTS
from player_gear import Worn
from reference_calibrate import Reference
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls
from verify_utility import primary

ITEMS = (9414,280016,17754,22207,18505,280026,280068)


def measure(database,bundle,reference,report,iterations):
    catalog = MarketCatalog.load(database)
    require((reference/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Different WoWSims")
    sources = {i:[[z,r["npcId"]] for z,zone in locations().items() for r in zone["drops"] if r["id"]==i] for i in ITEMS}
    require(all(sources.values()),"Missing dungeon source")
    rows, skipped = [], []
    with Reference(reference/"score") as direct, Reference(reference/"score-skill") as controls_engine:
        for spec,(_,_,_,player) in controls(bundle,catalog):
            if spec.endswith("-orc-control"):
                continue
            for ident in ITEMS:
                for index in player.eligible_slots(catalog.items[ident]):
                    slot = NATIVE_SLOTS[index]
                    gear = list(player.original)
                    gear[index] = Worn(ident)
                    if not player.valid(gear):
                        skipped.append([spec,ident,slot,"Incompatible with unchanged slots"])
                        continue
                    request = primary(player,index,ident)
                    request["simOptions"]["iterations"] = iterations
                    removed = deepcopy(request)
                    removed["raid"]["parties"][0]["players"][0]["equipment"]["items"][index]["id"] += 81000000
                    full = direct.score(request)
                    original = controls_engine.score(request)
                    reduced = controls_engine.score(removed)
                    require(full==original and min(full)>0 and min(reduced)>0 and
                            len(full)==len(reduced)==iterations,"Clone installation changed the original")
                    result = paired(reduced,full,1)
                    rows.append(dict(spec=spec,id=ident,slot=slot,sources=sources[ident],
                                     item=digest(catalog.items[ident]),request=digest(request),
                                     full=digest(full),original=digest(original),removed=digest(reduced),**result))
                    print(spec,ident,slot,result["identicalFights"],result["dpsPerUnit"],flush=True)
    require({r["id"] for r in rows}==set(ITEMS) and any(r["full"]!=r["removed"] for r in rows),
            "No active control or missing item")
    report.write_text(json.dumps(dict(reference=WOWSIMS,catalog=CATALOG_SHA256,iterations=iterations,
                                      rows=rows,skipped=skipped),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","reference","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--iterations",type=int,choices=(96,750),default=750)
    measure(**vars(parser.parse_args()))
