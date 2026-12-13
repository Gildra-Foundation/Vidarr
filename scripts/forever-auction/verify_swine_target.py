"""Check whether changing only the creature family changes the winning gloves on DEV."""
import argparse
import json
from pathlib import Path

from verify_dev_gear import FIELDS, require, run
from verify_swine_search import body
from verify_ironweave_ranking import measure


def target(family):
    request = body("hunter-marksmanship")
    request["profile"]["encounter"]["targets"][0].update(mobType="MobTypeBeast",creatureFamily=int(family))
    return request


def capture(output):
    rows = []
    for family in (0,7):
        job = run(target(family))
        change, = job["bestDps"]["changes"]
        print(family,change["item"],job["bestDps"]["gain"],flush=True)
        require(job["domainExhausted"] and job["scored"]==3 and job["simulationFights"]==2250
                and not job.get("native") and change["item"]=={"id":10760 if family else 10765},
                "Wrong family ranking or extrapolated native estimate")
        rows.append(dict(family=family,**{k:job[k] for k in FIELDS if k in job}))
    output.write_text(json.dumps(rows,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--database",type=Path)
    parser.add_argument("--reference",type=Path)
    args = parser.parse_args()
    if args.database and args.reference:
        cases = {str(i):("hunter-marksmanship",6,"razorfen-downs",3) for i in (0,7)}
        measure(args.database,args.reference,args.output,cases,target)
    elif args.database or args.reference:
        parser.error("Provide both --database and --reference")
    else:
        capture(args.output)
