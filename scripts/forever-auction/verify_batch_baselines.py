"""Recompute the three weapon changes with the native starting item in WoWSims."""
import argparse
import json
from pathlib import Path
from statistics import mean

from calibrate import digest, paired
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_batch_search import CASES
from verify_dev_gear import require
from verify_native_drops import controls
from verify_utility import primary


def measure(database,bundle,reference,folder):
    catalog = MarketCatalog.load(database)
    profiles = dict(controls(bundle,catalog))
    measured = {}
    with Reference(reference/"score") as direct:
        for i in (13937,11750,17780):
            spec,_,index = CASES[str(i)]
            _,_,original,player = profiles[spec]
            start = original["main_hand"]
            scores = []
            for ident in (start,i):
                require(index in player.eligible_slots(catalog.items[ident]),"Illegal starting item")
                request = primary(player,index,ident)
                request["simOptions"]["iterations"] = 750
                scores.append(direct.score(request))
            before, after = scores
            ranking = json.loads((folder/"occupied-rank"/f"{i}.json").read_bytes())
            row, = [r for r in ranking["rows"] if r["id"]==i]
            require(len(before)==len(after)==750 and min(before+after)>0 and digest(after)==row["sha"],
                    "Changed final equipment")
            measured[i] = dict(start=start, name=catalog.items[start]["name"], baseline=mean(before),
                               dps=mean(after), before=digest(before), after=digest(after), **paired(before,after,1))
            print(i, start, measured[i]["dpsPerUnit"], measured[i]["standardError"],flush=True)
    (folder/"matched.json").write_text(json.dumps(measured,indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","reference","folder"):
        parser.add_argument("--"+key,type=Path,required=True)
    measure(**vars(parser.parse_args()))
