"""Reproduce the hunter legs gain with independent stat-only WoWSims inputs."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from calibrate import digest, paired
from inventory import WOWSIMS
from market_jobs import import_request
from reference_calibrate import Reference
from verify_dev_gear import require
from verify_stationary_search import body


def run(bundle,folder):
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Unexpected WoWSims")
    case = json.loads((folder/"complete.json").read_bytes())["cases"]["smelting"]
    item, = [r for r in case["rows"] if r["id"]==5199]
    q = import_request(body("smelting")["profile"])
    q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
    tests = {}
    with Reference(bundle/"score") as direct:
        base = direct.score(q)
        require(digest(base)==case["samples"],"Different hunter baseline")
        for name,stats in (("stamina",{2:7}),("spirit",{13:5}),("armor",{27:76}),("all",{2:7,13:5,27:76})):
            trial = deepcopy(q)
            p = trial["raid"]["parties"][0]["players"][0]
            require(not p.get("bonusStats"),"Unexpected profile bonus")
            p["bonusStats"] = {"stats":[stats.get(i,0) for i in range(39)]}
            scores = direct.score(trial)
            require(len(scores)==750 and min(scores)>0,"Incomplete scores")
            tests[name] = dict(stats=stats,scores=digest(scores),**paired(base,scores,1))
            print(name,tests[name]["dpsPerUnit"],flush=True)
    require(tests["all"]["scores"]==item["samples"],"Different injected result")
    (folder/"primary-stats.json").write_text(json.dumps(tests,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bundle","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    run(**vars(parser.parse_args()))
