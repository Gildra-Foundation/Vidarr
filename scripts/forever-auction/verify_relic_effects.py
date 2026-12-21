"""Measure primary DPS effects against both effectless and empty relic slots."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from calibrate import digest, paired
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_remaining_effects import placements

RELICS = {22397:"druid-balance",23198:"druid-balance",22395:"shaman-elemental",
          22400:"paladin-retribution",23201:"paladin-retribution"}


def measure(database,bundle,report):
    catalog = MarketCatalog.load(database)
    rows = []
    with Reference(bundle/"score-pair") as direct, Reference(bundle/"score-pair-effect") as probe:
        for info,q in placements(catalog,RELICS):
            i = info["id"]
            require(q and info["spec"]==RELICS[i] and info["slot"]==16,"Unexpected relic")
            q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            def change(item):
                other = deepcopy(q)
                other["raid"]["parties"][0]["players"][0]["equipment"]["items"][16] = item
                return other
            full = direct.score(q)
            stripped = probe.score(change({"id":i+82000000}))
            empty = direct.score(change({}))
            require(full==probe.score(q) and stripped==empty and len(full)==750
                    and min(full+empty)>0,"Uncontrolled comparison")
            row = dict(**info,request=digest(q),full=digest(full),stripped=digest(stripped),
                       empty=digest(empty),**paired(empty,full,1))
            rows.append(row)
            print(i,row["dpsPerUnit"],row["standardError"],flush=True)
    require(len(rows)==5 and {r["id"] for r in rows}==set(RELICS),"Missing relic")
    report.write_text(json.dumps(rows,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
