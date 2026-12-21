"""Reproduce the live set comparison with raw stat changes and unchanged items."""
import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
import statistics

from calibrate import COVERAGE
from inventory import WOWSIMS
from market_jobs import demos, import_request
from reference_calibrate import Reference, perturb
from verify_dev_gear import require
from verify_pair_effects import digest

# The pinned WoWSims spells 1299734, 9106 and 9336 respectively.
# The last case changes both the melee and ranged attack power fields.
CASES = (
    ("mage-fire",5,14626,0,14629,"scholomance",(),((122,2),)),
    ("hunter-marksmanship",8,6473,0,10410,"wailing-caverns",(),((162,2),)),
    ("hunter-marksmanship",8,6473,10410,18524,"dire-maul",((162,2),),()),
    ("hunter-marksmanship",8,6473,10410,16678,"stratholme",((162,2),),((186,3),)),
)
STATS = {(122,2):{"StatHitRating":5},(162,2):{"StatIntellect":10},
         (186,3):{"StatAttackPower":30,"StatRangedAttackPower":30}}


def subtract(document, thresholds):
    for threshold in thresholds:
        for stat,value in STATS[threshold].items():
            document = perturb(document,COVERAGE["marketStatIndices"][stat],-value)
    return document


def verify(bundle,reports):
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Unexpected WoWSims")
    rows = []
    with Reference(bundle/"score") as engine:
        for spec,index,chest,old,item,zone,lost,gained in CASES:
            before = import_request(deepcopy(demos()[spec]))
            before["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            gear = before["raid"]["parties"][0]["players"][0]["equipment"]["items"]
            gear[4] = {"id":chest}
            gear[index] = {"id":old} if old else {}
            if zone=="stratholme":
                gear[5],gear[7] = {"id":16681},{"id":16680}
            after = deepcopy(before)
            after["raid"]["parties"][0]["players"][0]["equipment"]["items"][index] = {"id":item}
            a,b = engine.score(before),engine.score(after)
            left = engine.score(subtract(before,lost)) if lost else a
            right = engine.score(subtract(after,gained)) if gained else b
            require(all(len(s)==750 for s in (a,b,left,right)),"Incomplete paired samples")
            total = [y-x for x,y in zip(a,b,strict=True)]
            without = [y-x for x,y in zip(left,right,strict=True)]
            effects = [x-y for x,y in zip(total,without,strict=True)]
            samples = dict(before=a,after=b,withoutBefore=left,withoutAfter=right)
            row = dict(spec=spec,zone=zone,item=item,oldItem=old,slot=index,baseline=statistics.mean(a),
                       dps=statistics.mean(b),gain=statistics.mean(total),error=statistics.stdev(total)/math.sqrt(750),
                       withoutGain=statistics.mean(without),contribution=statistics.mean(effects),
                       standardError=statistics.stdev(effects)/math.sqrt(750),gained=gained,lost=lost,
                       digests={k:digest(v) for k,v in samples.items()},samples=samples)
            print(zone,row["gain"],row["withoutGain"],row["contribution"],row["standardError"],flush=True)
            rows.append(row)
    report = dict(engine=WOWSIMS,seed=3241701,iterations=750,rows=rows)
    (reports/"forever-threshold-direct.json").write_text(json.dumps(report,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle",type=Path,required=True)
    parser.add_argument("--reports",type=Path,required=True)
    verify(**vars(parser.parse_args()))
