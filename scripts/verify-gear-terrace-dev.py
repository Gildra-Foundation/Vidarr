"""Capture scoped, guest-isolated searches on either side of the Terrace rollout."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().with_name("forever-auction")))
from verify_armor_swaps import control
from verify_dev_gear import FIELDS, check, require, run


def capture(directory, before):
    directory.mkdir(exist_ok=True)
    for spec,slot,item in [("hunter-marksmanship",6,280026),("paladin-retribution",4,280027),
                           ("mage-fire",16,280031),("mage-fire",12,280032)]:
        for mode in (["loot"] if before else ["loot","combined"]):
            body = dict(profile=control(spec,slot),source=mode,mode="full",slots=[slot],locations=["shapers-terrace"])
            if mode=="combined":
                body.update(house=113 if spec=="hunter-marksmanship" else 111,budgetGold=0)
            job = run(body)
            check(job["bestDps"],job)
            change, = job["bestDps"]["changes"]
            require(change["item"]=={"id":item} and job["domainExhausted"],"Changed exhaustive result")
            report = {k:job[k] for k in (*FIELDS,"observedRates")}
            (directory/f"{slot}-{mode}.json").write_text(json.dumps(report,indent=2)+"\n")
            print(spec,slot,mode,job["scored"],item,len(change["sources"]),flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("--before",action="store_true")
    args = parser.parse_args()
    capture(args.directory,args.before)
