"""Measure Energetic Rod restores and DPS independently of unrelated engine changes."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from statistics import mean
import subprocess

from calibrate import digest,paired
from inventory import WOWSIMS
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_december_effects import CANDIDATE
from verify_dev_gear import require
from verify_remaining_effects import placements

ROD = 18321


def observed(binary,request):
    process = subprocess.run([binary],input=json.dumps(request)+"\n",text=True,capture_output=True,check=True,timeout=120)
    samples = json.loads(process.stdout)["scores"]
    counter = json.loads(process.stderr)
    require(0<=counter["actual"]<=counter["gain"]==48*counter["events"] and len(samples)==750
            and min(samples)>0,"Invalid resource counter")
    return samples,counter


def verify(database,bundle,mode,report):
    catalog = MarketCatalog.load(database)
    revision = (bundle/"WOWSIMS-REVISION").read_text().strip()
    require(revision==(CANDIDATE if mode=="upstream" else WOWSIMS),"Wrong build")
    result = []
    stock = mode=="release"
    with Reference(bundle/("score-pair" if stock else "score")) as direct:
        for info,q in placements(catalog,[ROD]):
            if not q:
                continue
            require(info["slot"]==14 and not info["clear"],"Wrong placement")
            q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            plain = deepcopy(q)
            plain["raid"]["parties"][0]["players"][0]["equipment"]["items"][14]["id"] += 82000000
            full = direct.score(q)
            if stock:
                with Reference(bundle/"score-pair-effect") as probe:
                    base = probe.score(plain)
                    require(full==probe.score(q)==base,"Unexpected existing effect")
                stats = None
            else:
                original,stats = observed(bundle/"score-rod",q)
                base,blank = observed(bundle/"score-rod",plain)
                require(full==original and not any(blank.values()),"Probe drift or contaminated clone")
            row = dict(**info,request=digest(q),full=digest(full),plain=digest(base),dps=mean(full),
                       mana=stats,**paired(base,full,1))
            result.append(row)
            print(info["spec"],row["dpsPerUnit"],stats,flush=True)
    require(len(result)==6,"Missing profile")
    report.write_text(json.dumps(dict(mode=mode,revision=revision,rows=result),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--mode",choices=("release","upstream","isolated"),required=True)
    verify(**vars(parser.parse_args()))
