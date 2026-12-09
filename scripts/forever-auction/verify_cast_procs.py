"""Measure damage on spell casts even when a main-hand weapon never swings."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from calibrate import digest
from variants import MarketCatalog
from verify_conditional_events import SPECS, placements
from verify_defensive_events import observe
from verify_dev_gear import require

SPELLS = {11750:"1300782",17780:"27860"}


def measure(database,probe,folder):
    catalog = MarketCatalog.load(database)
    base = {(v["spec"],v["id"]):v for v in map(json.loads,(folder/"events.jsonl").read_text().splitlines())}
    rows = []
    for info,q in placements(catalog,SPELLS):
        spec,i = info["spec"],info["id"]
        if info["slot"]!=14 or spec not in SPECS or q is None:
            continue
        row = base[spec,i]
        q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
        require(not row["main"] and digest(q)==row["request"],"Wrong rotation")
        clone = deepcopy(q)
        clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][14]["id"] += 82000000
        full,clean = [observe(probe,v) for v in (q,clone)]
        print(spec,i,full["damage"],flush=True)
        require(full["scores"]==row["full"] and clean["scores"]==row["stripped"] and not clean["damage"],
                "Unexpected scores or damage")
        active = spec!="hunter-marksmanship"
        require((full["scores"]!=clean["scores"])==active and
                (full["damage"].get(SPELLS[i],0)>0)==active,"Unexpected spell trigger")
        rows.append(dict(**info,full=full,clean=clean))
    require(len(rows)==12,"Missing spell control")
    (folder/"casts.json").write_text(json.dumps(rows,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","probe","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
