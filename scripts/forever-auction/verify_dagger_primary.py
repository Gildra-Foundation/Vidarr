"""Isolate both Distracting Dagger modifiers on a legal ranged hunter loadout."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from calibrate import digest
from inventory import WOWSIMS
from loot_sources import locations
from market_jobs import import_request
from player_gear import PlayerGear
from reference_calibrate import Reference, perturb
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require
from verify_expertise_search import body


def measure(database,bundle,stats,report):
    for folder in (bundle,stats):
        require((folder/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Different WoWSims")
    catalog = MarketCatalog.load(database)
    item = catalog.items[18392]
    s = item["scalingOptions"]["0"]
    require(s["stats"]["21"]==5 and s["weaponSkills"]==[dict(skill=9,value=1)],"Changed dagger")
    sources = [[k,d["npcId"]] for k,z in locations().items() for d in z["drops"] if d["id"]==18392]
    require(sources==[["dire-maul",11486]],"Different source")
    q = import_request(body("dire-maul")["profile"])
    q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
    pack = q["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    require(pack[14]=={"id":6220} and not pack[15].get("id"),"Wrong initial gear")
    pack[15] = {"id":18392}
    player = PlayerGear(q,catalog)
    require(player.valid(player.original) and player.eligible_slots(item)==(15,),"Illegal dagger")
    clone = deepcopy(q)
    clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][15]["id"] += 81000000
    with (Reference(bundle/"score") as direct, Reference(bundle/"score-skill") as skill,
          Reference(stats/"score") as expertise):
        scores = direct.score(q)
        require(len(scores)==750 and min(scores)>0,"Invalid trials")
        checks = dict(original=skill.score(q),withoutSkill=skill.score(clone),
                      withoutExpertise=expertise.score(perturb(q,21,-5,15)),
                      withoutBoth=skill.score(perturb(clone,21,-5)))
        for key,values in checks.items():
            require(values==scores,"Changed scores for "+key)
    report.write_text(json.dumps(dict(reference=WOWSIMS,catalog=CATALOG_SHA256,id=18392,item=digest(item),
        spec="hunter-marksmanship",slot="off_hand",request=digest(q),sources=sources,iterations=750,
        full=digest(scores),checks={k:digest(v) for k,v in checks.items()}),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","stats","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
