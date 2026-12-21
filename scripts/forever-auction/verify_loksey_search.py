"""Reproduce the two Scarlet Monastery slot-17 alternatives with and without the beast bonus."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from market_jobs import demos
from native_mobs import TYPES
from verify_dev_gear import FIELDS, require, run

CASES = [(spec, target) for spec in ("rogue-combat", "warrior-fury") for target in (1, 3)]


def body(spec, target):
    profile = deepcopy(demos()[spec])
    profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][16] = {}
    profile["encounter"]["targets"][0]["mobType"] = "MobType"+TYPES[target]
    return dict(profile=profile, source="loot", mode="full", locations=["scarlet-monastery"], slots=[16])


def capture(folder):
    folder.mkdir(exist_ok=True, parents=True)
    for spec,target in CASES:
        job = run(body(spec,target))
        data = {k:job[k] for k in FIELDS + ("visited","domainSize") if k in job}
        expected = 274292 if target==1 else 274293
        require(job["domainExhausted"] and job["visited"]==int(job["domainSize"])==job["scored"]==3
                and job["simulationFights"]==2250 and len(job["bestDps"]["changes"])==1
                and job["bestDps"]["changes"][0]["item"]=={"id":expected},"Different Scarlet Monastery winner")
        (folder/f"{spec}-{target}.json").write_text(json.dumps(data,indent=2)+"\n")
        print(spec,target,job["scored"],job["domainExhausted"],[x["item"] for x in job["bestDps"]["changes"]],
              job["bestDps"]["gain"],job.get("native",{}).get("gain"),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    capture(parser.parse_args().folder)
