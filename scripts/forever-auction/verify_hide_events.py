"""Measure physical retaliation and mitigation independently from personal DPS."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from calibrate import digest
from market_jobs import demos, import_request
from native_regen import REVISIONS
from player_gear import PlayerGear
from variants import MarketCatalog
from verify_defensive_events import observe
from verify_dev_gear import require
from verify_utility import primary


EFFECTS = (6629,6907)


def validate(mode, full, stripped):
    require(full==stripped,"Unexpected active handler")
    if mode=="none":
        require(full["enemyDamage"]==full["taken"]==0,"Incoming damage")
    else:
        require(full["enemyDamage"]>0,"Missing incoming control")


def measure(database, reference, output):
    catalog = MarketCatalog.load(database)
    require((reference/"WOWSIMS-REVISION").read_text().strip()==REVISIONS["reference"],"Different engine")
    rows = []
    for spec in ("warrior-fury",):
        player = PlayerGear(import_request(demos()[spec]), catalog)
        for ident in EFFECTS:
            index = max(player.eligible_slots(catalog.items[ident]))
            for mode in ("none","physical","fire"):
                q = primary(player,index,ident)
                q["simOptions"]["iterations"] = 750
                if mode!="none":
                    q["raid"]["tanks"] = [dict(type="Player",index=0)]
                    q["encounter"]["targets"][0].update(minBaseDamage=90,swingSpeed=2,
                                                        spellSchool=2 if mode=="fire" else 0)
                clone = deepcopy(q)
                clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][index]["id"] += 82000000
                full, stripped = [observe(reference/"score-pair-defense", v) for v in (q,clone)]
                print(spec,ident,mode,full["enemyDamage"]-stripped["enemyDamage"],flush=True)
                validate(mode,full,stripped)
                rows.append(dict(spec=spec,id=ident,index=index,mode=mode,request=digest(q),
                                 full=full,stripped=stripped))
                output.with_suffix(".partial").write_text(json.dumps(rows,indent=2)+"\n")
    output.with_suffix(".partial").replace(output)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","reference","output"):
        parser.add_argument("--"+key,type=Path,required=True)
    measure(**vars(parser.parse_args()))
