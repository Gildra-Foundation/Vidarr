"""Find the best gloves in Razorfen Downs for each profile that can wear leather."""
import argparse
import json
from pathlib import Path
from statistics import mean

from calibrate import digest, paired
from inventory import WOWSIMS
from player_gear import Worn
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import require
from verify_ironweave_ranking import inputs

SPECS = ("hunter-marksmanship","paladin-retribution","rogue-combat","warrior-fury",
         "druid-balance","shaman-elemental")


def body(spec):
    return dict(profile=control(spec,6),slots=[6],mode="full",source="loot",locations=["razorfen-downs"])


def measure(database,bundle,output):
    catalog = MarketCatalog.load(database)
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Different WoWSims")
    cases = {}
    with Reference(bundle/"score") as direct:
        for spec in SPECS:
            player,book = inputs(spec,catalog,body)
            require(player.valid(player.original) and not player.original[6].base,"Expected empty gloves")
            base = player.fight(direct,player.original)
            rows = []
            for v,sources in book.drops.items():
                if 6 not in player.eligible_slots(catalog.items[v.base]):
                    continue
                gear = list(player.original)
                gear[6] = Worn(v.base,v.suffix)
                require(not v.suffix and player.valid(gear) and player.receipt(gear,book,0)==(0,()),"Invalid gloves")
                scores = player.fight(direct,gear)
                require(len(scores)==len(base)==750 and min(scores+base)>0,"Invalid samples")
                rows.append(dict(id=v.base,npcs=sorted(s["npcId"] for s in sources),samples=digest(scores),
                                 dps=mean(scores),**paired(base,scores,1)))
            require({r["id"] for r in rows}=={10760,10765} and len(rows)==2,"Different glove pool")
            winner = max((x for x in rows if x["dpsPerUnit"]>1.96*x["standardError"]),
                         default={"id":0},key=lambda x:x["dps"])
            cases[spec] = dict(rows=rows,winner=winner["id"],baseline=mean(base),samples=digest(base))
            print(spec,winner["id"],[round(x["dpsPerUnit"],3) for x in rows],flush=True)
    output.write_text(json.dumps(dict(reference=WOWSIMS,cases=cases),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
