"""Exercise both incoming and unopposed melee controls on the same gear."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from calibrate import digest, paired
from native_reactive import EFFECTS, project
from player_gear import PlayerGear
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls
from verify_stationary import run
from verify_utility import primary


def incoming(database,bundle,reference,probe,report,specs):
    catalog = MarketCatalog.load(database)
    results = []
    with Reference(reference/"score") as direct, Reference(reference/"score-effect") as stripped:
        for spec,(_,_,_,player) in controls(bundle,catalog):
            if spec not in specs:
                continue
            for ident in EFFECTS:
                index, = player.eligible_slots(catalog.items[ident])
                q = primary(player,index,ident)
                q["simOptions"].update(iterations=750)
                q["raid"]["tanks"] = [dict(type="Player",index=0)]
                q["encounter"]["targets"][0].update(minBaseDamage=10,swingSpeed=1)
                for shield in ([False,True] if ident==276742 else [False]):
                    if shield:
                        pack = q["raid"]["parties"][0]["players"][0]["equipment"]["items"]
                        pack[14:16] = [{"id":2244},{"id":1203}]
                    actual = PlayerGear(q,catalog)
                    require(actual.valid(actual.original),"Incompatible tank gear")
                    clone = deepcopy(q)
                    clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][index]["id"] += 82000000
                    full = direct.score(q)
                    clean = stripped.score(clone)
                    require(len(full)==len(clean)==750 and min(full+clean)>0,"Incomplete tank trial")
                    delta = paired(clean,full,1)
                    # Deflection needs a shield, mana restoration needs a mana user.
                    active = ident==18326 or shield or (ident==274651 and spec=="paladin-retribution")
                    require((full!=clean)==active,"Unexpected trigger response")
                    results.append(dict(spec=spec,id=ident,shield=shield,request=digest(q),full=digest(full),
                                        stripped=digest(clean),**delta))
                    print(spec,ident,shield,delta["dpsPerUnit"],delta["identicalFights"],flush=True)
    report.write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","reference","probe","report"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--incoming",action="store_true")
    args = vars(parser.parse_args())
    args["specs"] = ["paladin-retribution","warrior-fury"]
    if args.pop("incoming"):
        incoming(**args)
    else:
        run(**args,effects=EFFECTS,convert=project)
