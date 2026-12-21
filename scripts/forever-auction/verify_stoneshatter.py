"""Remove only Stoneshatter's one percent ranged hit on three measured rotations."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from calibrate import digest, paired
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_remaining_effects import placements


def measure(database,reference,folder):
    catalog = MarketCatalog.load(database)
    base = {r["spec"]:r for r in map(json.loads,(folder/"events.jsonl").read_text().splitlines()) if r["id"]==18388}
    rows = []
    with Reference(reference/"score-effect") as direct:
        for info,q in placements(catalog,[18388]):
            spec = info["spec"]
            q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            def clone(offset,light=False):
                trial = deepcopy(q)
                trial["raid"]["parties"][0]["players"][0]["equipment"]["items"][16]["id"] += offset
                if light:
                    items = trial["raid"]["parties"][0]["players"][0]["equipment"]["items"]
                    items[:14] = [{} for _ in range(14)]
                return direct.score(trial)
            full,clean = clone(82000000),clone(83000000)
            require(digest(q)==base[spec]["request"] and digest(full)==base[spec]["stripped"]
                    and len(clean)==len(full)==750 and min(clean)>0,"Changed primary result")
            print(spec,full==clean,flush=True)
            if spec=="hunter-marksmanship":
                high,low = clone(82000000,True),clone(83000000,True)
                require(len(high)==len(low)==750 and min(high+low)>0 and high!=low,"Inactive positive control")
                (folder/"hit-control.json").write_text(json.dumps(dict(high=digest(high),low=digest(low),
                    **paired(low,high,1)),indent=2)+"\n")
            else:
                require(full==clean,"Ranged hit affected a melee profile")
            rows.append(dict(spec=spec,full=digest(full),clean=digest(clean),**paired(clean,full,1)))
    require(len(rows)==3,"Missing ranged hit profiles")
    (folder/"hit.json").write_text(json.dumps(rows,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","reference","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
