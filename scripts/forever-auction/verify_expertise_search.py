"""Measure the Blackmaw Hold main-hand competition on an occupied hunter slot."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from market_jobs import demos
from verify_dev_gear import FIELDS, check, require, run


def body(zone="blackmaw-hold"):
    profile = deepcopy(demos()["hunter-marksmanship"])
    gear = profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    require(not gear[15].get("id"),"Unexpected off-hand")
    gear[14] = {"id":6220}
    return dict(profile=profile,source="loot",mode="full",slots=[14],locations=[zone])


def capture(report,zone):
    job = run(body(zone))
    count = 4 if zone=="blackmaw-hold" else 10
    check(job["bestDps"],job)
    require(job["domainExhausted"] and job["visited"]==int(job["domainSize"])==job["scored"]==count
            and job["simulationFights"]==count*750,"Different search domain")
    data = {k:job[k] for k in FIELDS+("visited","domainSize") if k in job}
    report.write_text(json.dumps(data,indent=2)+"\n")
    print(job["bestDps"]["changes"][0]["item"],job["bestDps"]["gain"],job.get("native",{}).get("gain"))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path)
    parser.add_argument("--zone",choices=("blackmaw-hold","blackrock-spire"),default="blackmaw-hold")
    capture(**vars(parser.parse_args()))
