"""Measure off-hand effects with and without enemy attacks, including actual blocks."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from calibrate import digest
from market_jobs import demos, import_request
from native_utility import ENCOUNTER
from player_gear import PlayerGear
from variants import MarketCatalog
from verify_defensive_events import observe
from verify_dev_gear import require

SHIELDS = {7726:"1293539",13375:"17496",274608:"1295065"}
CLAW = 17738


def request(catalog,spec,ident,attacking):
    q = import_request(deepcopy(demos()[spec]))
    q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
    require(digest(q["encounter"])==ENCOUNTER and not q["raid"].get("tanks"),"Unexpected target")
    p = q["raid"]["parties"][0]["players"][0]
    items = p["equipment"]["items"]
    if spec=="hunter-marksmanship":
        items[14] = {"id":6220}
    items[15] = {"id":ident}
    if attacking:
        p["inFrontOfTarget"] = True
        q["raid"]["tanks"] = [dict(type="Player",index=0)]
        q["encounter"]["targets"][0].update(minBaseDamage=90,swingSpeed=2,spellSchool=0)
    player = PlayerGear(q,catalog)
    require(player.valid(player.original),"Invalid off-hand trial")
    return q


def measure(database,probe,folder):
    catalog = MarketCatalog.load(database)
    cases = [("warrior-fury",i,mode) for i in SHIELDS for mode in (False,True)]
    cases += [(s,CLAW,False) for s in ("hunter-marksmanship","rogue-combat","warrior-fury")]
    with (folder/"events.jsonl").open("x") as stream:
        for spec,i,mode in cases:
            q = request(catalog,spec,i,mode)
            clone = deepcopy(q)
            clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][15]["id"] += 82000000
            full,clean = [observe(probe,v) for v in (q,clone)]
            print(spec,i,mode,full["blocks"],full["damage"],full==clean,flush=True)
            data = dict(spec=spec,id=i,attacking=mode,request=digest(q),item=digest(catalog.items[i]),
                        full=full,clean=clean)
            stream.write(json.dumps(data,allow_nan=False)+"\n")
            stream.flush()


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","probe","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
