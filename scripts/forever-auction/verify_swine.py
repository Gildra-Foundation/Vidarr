"""Measure Swine Fists with and without the required creature family."""
import argparse
from copy import copy, deepcopy
import json
from pathlib import Path

from calibrate import digest, paired
from market_jobs import demos, import_request
from native_loot import passive_row
from native_regen import REVISIONS
from player_gear import PlayerGear
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_stationary import run
from verify_utility import primary


def project(catalog, ident, engine, spec, slot, gear):
    plain = copy(catalog)
    item = deepcopy(catalog.items[ident])
    require(ident==10760 and item.pop("creatureFamilies")==[7] and slot=="hands", "Wrong family")
    del item["itemEffects"]
    plain.items = catalog.items | {ident:item}
    return passive_row(plain,ident,engine,gear.values(),spec=spec,slot=slot)


def measure(database, reference, folder):
    catalog = MarketCatalog.load(database)
    require((reference/"WOWSIMS-REVISION").read_text().strip()==REVISIONS["reference"],"Different engine")
    rows = []
    with Reference(reference/"score") as direct, Reference(reference/"score-effect") as clean:
        for spec,request in demos().items():
            player = PlayerGear(import_request(request),catalog)
            if 6 not in player.eligible_slots(catalog.items[10760]):
                continue
            for family in (0,7):
                q = primary(player,6,10760)
                q["simOptions"]["iterations"] = 750
                q["encounter"]["targets"][0].update(mobType="MobTypeBeast",creatureFamily=family)
                clone = deepcopy(q)
                clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][6]["id"] += 82000000
                full, stripped = direct.score(q), clean.score(clone)
                change = paired(stripped,full,1)
                print(spec,family,change["dpsPerUnit"],change["identicalFights"],flush=True)
                require(len(full)==len(stripped)==750 and min(full+stripped)>0
                        and (full!=stripped)==bool(family), "Unexpected family interaction")
                rows.append(dict(spec=spec,family=family,request=digest(q),full=digest(full),
                                 stripped=digest(stripped),**change))
    require(len(rows)==12,"Incomplete family matrix")
    (folder/"family.json").write_text(json.dumps(rows,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","reference","probe","folder"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--vacant",action="store_true")
    args = vars(parser.parse_args())
    folder = args.pop("folder")
    if args.pop("vacant"):
        vacant = {"rogue-combat":"hands","warrior-fury":"hands"}
        run(**args,report=folder/"vacant.json",specs=vacant,effects={10760:(1293782,)},
            convert=project,vacant=vacant)
    else:
        measure(args["database"], args["reference"], folder)
        run(**args,report=folder/"proof.json",specs=demos(),effects={10760:(1293782,)},convert=project)
