"""Measure and restore each two-piece effect with all equipped items unchanged."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from math import sqrt
import os
from pathlib import Path
from statistics import mean, stdev
from struct import pack
from unittest.mock import patch

from calibrate import COVERAGE
from inventory import WOWSIMS
from market_jobs import demos, import_request
from reference_calibrate import Reference, perturb
from verify_dev_gear import require

# sim/common/forever/items_sets.go (1299734), item_sets_auto_gen.go (9106)
# and sim/core/spelldata/spells_auto_gen.go at WOWSIMS.
CASES = (
    (122, "mage-fire", 5, 14626, 14629, 1299734, "StatHitRating", 5, "forever-set"),
    (162, "hunter-marksmanship", 8, 6473, 10410, 9106, "StatIntellect", 10, "forever-hunter"),
)


def digest(scores):
    return sha256(pack(f"<{len(scores)}d", *scores)).hexdigest()


def measure(bundle, reports):
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS, "Wrong engine")
    rows=[]
    for key,spec,index,other,ident,spell,stat,value,prefix in CASES:
        # Only the negative-control process consumes this environment value.
        with patch.dict(os.environ, WOWSIMS_CONTROL_SET=str(key)), Reference(bundle/"score") as standard, \
                Reference(bundle/"score-no-pair") as disabled:
            profile=import_request(deepcopy(demos()[spec]))
            profile["simOptions"]=dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            gear=profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
            original_chest=gear[4]
            gear[index]={}
            gear[4]={"id":other}
            before=standard.score(profile)
            require(before==disabled.score(profile), "Removing an inactive bonus changed the baseline")
            gear[4]=original_chest
            gear[index]={"id":ident}
            single=standard.score(profile)
            require(single==disabled.score(profile), "Removing an inactive bonus changed the fights")
            gear[4]={"id":other}
            active=standard.score(profile)
            off=disabled.score(profile)
            field=COVERAGE["marketStatIndices"][stat]
            restored=disabled.score(perturb(profile,field,value,index))
            removed=standard.score(perturb(profile,field,-value,index))
            require(active==restored and off==removed, f"Independent stat controls differ for {spec}")
            require(active==standard.score(profile) and off==disabled.score(profile), "Nonrepeatable samples")
            delta=[a-b for a,b in zip(active,off,strict=True)]
            require(len(delta)==750 and active!=off, "Missing two-piece measurements")
            after_loss=deepcopy(profile)
            after_loss["raid"]["parties"][0]["players"][0]["equipment"]["items"][index]={}
            lost=standard.score(after_loss)
            require(lost==before, "Removing the second item did not restore the baseline")
            loss=[a-b for a,b in zip(lost,active,strict=True)]
            samples=dict(single=single,active=active,disabled=off,restored=restored,removed=removed,baseline=before,lost=lost)
            row=dict(spec=spec,setId=key,spell=spell,stat=stat,value=value,members=[other,ident],
                     single=mean(single),active=mean(active),disabled=mean(off),gain=mean(delta),
                     standardError=stdev(delta)/sqrt(len(delta)),prefix=prefix,
                     loss=mean(loss),lossStandardError=stdev(loss)/sqrt(len(loss)),
                     digests={k:digest(v) for k,v in samples.items()},samples=samples)
            print(spec, row["active"], row["disabled"], row["gain"], row["standardError"],flush=True)
            rows.append(row)
    report=dict(engine=WOWSIMS,seed=3241701,iterations=750,seconds=120,rows=rows)
    (reports/"forever-pair-effects.json").write_text(json.dumps(report,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle",type=Path,required=True)
    parser.add_argument("--reports",type=Path,required=True)
    measure(**vars(parser.parse_args()))
