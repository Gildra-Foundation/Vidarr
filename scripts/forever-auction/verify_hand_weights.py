"""Measure the DPS of one additional weapon DPS in the two hands and ranged slot."""
import argparse
import gzip
import json
from pathlib import Path

from inventory import WOWSIMS
from market_jobs import demos
from market_search import WEAPON_FIELDS, slopes, weapon_perturb
from reference_calibrate import Reference
from slot_ratings import write_archive


def measure(scorer):
    result={}
    for name,p in demos().items():
        p["simOptions"]=dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
        _,result[name]=slopes(scorer,p,fields=WEAPON_FIELDS,add=weapon_perturb)
    return dict(engine=WOWSIMS,cases=result)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine",type=Path)
    parser.add_argument("archive",type=Path)
    parser.add_argument("--check",action="store_true")
    args=parser.parse_args()
    with Reference(args.engine) as sim:
        observed=measure(sim)
    if args.check:
        with gzip.open(args.archive) as f:
            if observed!=json.load(f):
                raise SystemExit("Weapon DPS calibration diverged")
    else:
        write_archive(args.archive,observed)
