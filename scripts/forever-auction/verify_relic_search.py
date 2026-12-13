"""One relic or no upgrade in five single-slot DEV searches."""
import argparse
import json
from pathlib import Path

from verify_armor_swaps import control
from verify_dev_gear import FIELDS, check, require, run
from verify_relic_effects import RELICS

ZONES = {22395:"blackrock-depths",22397:"blackrock-depths",22400:"blackrock-depths",
         23198:"stratholme",23201:"scholomance"}


def capture(folder, revision):
    folder.mkdir(exist_ok=True)
    for i,zone in ZONES.items():
        job = run(dict(profile=control(RELICS[i],16),source="loot",mode="full",slots=[16],locations=[zone]))
        data = {k:job[k] for k in FIELDS+("visited","domainSize","effectRevision") if k in job}
        (folder/f"{i}.json").write_text(json.dumps(dict(data,foreignGuestHTTP=404),indent=2)+"\n")
        best = job["bestDps"]
        print(i,job["scored"],job["visited"],best and best["gain"],flush=True)
        require(job["revision"]==revision and job["domainExhausted"]
                and job["scored"]==job["visited"]==int(job["domainSize"])==2
                and job["simulationFights"]==1500,"Incomplete relic search")
        if i==22395:
            check(best,job)
            change, = best["changes"]
            require(change["oldItem"]=={} and change["item"]=={"id":i}
                    and change["slot"]=="Ranged" and best["copper"]==0,"Wrong relic")
        else:
            require(best["changes"]==[] and best["gain"]==best["copper"]==0 and best["dps"]==job["baselineDps"]
                    and not job.get("bestValue") and "native" not in job,"Suggested a zero-gain relic")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("revision")
    capture(**vars(parser.parse_args()))
