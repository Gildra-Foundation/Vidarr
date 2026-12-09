"""Look for counterattacks on matched physical and stationary controls."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from calibrate import digest
from market_jobs import demos,import_request
from player_gear import PlayerGear
from variants import MarketCatalog
from verify_defensive_events import observe
from verify_dev_gear import require
from verify_utility import primary


def measure(database,probe,output):
    catalog = MarketCatalog.load(database)
    player = PlayerGear(import_request(demos()["warrior-fury"]),catalog)
    with output.open("x") as stream:
        for i in [273293,273839,6629]:
            slot = max(player.eligible_slots(catalog.items[i]))
            for mode in ("none","physical","blocked"):
                q = primary(player,slot,i)
                q["simOptions"].update(iterations=750)
                if mode=="blocked":
                    actor = q["raid"]["parties"][0]["players"][0]
                    actor["inFrontOfTarget"] = True
                    actor["equipment"]["items"][15] = {"id":1203}
                    checked = PlayerGear(q,catalog)
                    require(checked.valid(checked.original),"Invalid shield")
                if mode!="none":
                    q["raid"]["tanks"] = [dict(type="Player",index=0)]
                    q["encounter"]["targets"][0].update(minBaseDamage=90,swingSpeed=2,spellSchool=0)
                clone = deepcopy(q)
                clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][slot]["id"] += 82000000
                full,clean = [observe(probe,v) for v in (q,clone)]
                require((full["enemyDamage"]>0)==(mode!="none") and not clean["damage"],
                        "Unexpected attack control")
                if mode=="none":
                    require(full==clean and not full["damage"],"Retaliation on stationary target")
                if mode=="blocked":
                    require(min(full["blocks"],clean["blocks"])>0,"No actual blocks")
                print(i,mode,full["damage"],full==clean,flush=True)
                stream.write(json.dumps(dict(id=i,mode=mode,slot=slot,request=digest(q),full=full,clean=clean))+"\n")
                stream.flush()


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","probe","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
