"""Exercise the same Uldaman search with and without permission to replace the off-hand."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from market_jobs import demos
from verify_dev_gear import FIELDS, run, require, check


def capture(folder):
    folder.mkdir(exist_ok=True, parents=True)
    for mode in ("full","quick"):
        for second in (False,True):
            profile = deepcopy(demos()["mage-fire"])
            profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][14:16] = [
                {"id":5191}, {"id":15964}]
            slots = [14,15] if second else [14]
            job = run(dict(profile=profile,source="loot",mode=mode,locations=["uldaman"],slots=slots))
            result = {k:job[k] for k in FIELDS + ("visited","domainSize","quickComparison") if k in job}
            label = mode + ("-both" if second else "-main")
            (folder/(label+".json")).write_text(json.dumps(result, indent=2)+"\n")
            print(label, job["scored"], job["domainExhausted"], job["bestDps"]["gain"],
                  [(r["slot"], r["item"]) for r in job["bestDps"]["changes"]],flush=True)


def verify(folder,revision):
    for mode in ("full","quick"):
        for second in (False,True):
            name = mode + ("-both" if second else "-main") + ".json"
            old, current = [json.loads((folder/phase/name).read_bytes())
                            for phase in ("locked-before","locked-after")]
            for job in (old,current):
                require(job["mode"]==mode and job["slots"]==([14,15] if second else [14])
                        and job["locations"]==["uldaman"] and job["source"]=="loot"
                        and job["budgetCopper"]==0 and job["engineRevision"]==old["engineRevision"],
                        "Different hand search")
            expected = old["bestDps"]
            check(expected,old)
            require([(r["slot"], r["item"], r["acquisition"]) for r in expected["changes"]]==
                    [("MainHand", {"id":274432}, "loot"), ("OffHand", {}, "remove")]
                    and expected["changes"][1]["oldItem"]=={"id":15964}, "Missing reproduction")
            require(current["revision"]==revision!=old["revision"]
                    and current["baselineDps"]==old["baselineDps"], "Unexpected revision or baseline")
            if second:
                require(current["bestDps"]==expected and current["scored"]==old["scored"],
                        "Lost selected two-handed upgrade")
            else:
                require(current["scored"]==1 and not current["bestDps"]["changes"]
                        and current["bestDps"]["gain"]==0 and current["bestDps"]["dps"]==current["baselineDps"],
                        "Unselected off-hand changed")
            if mode=="full":
                require(current["domainExhausted"] and current["visited"]==int(current["domainSize"])
                        and current["quickComparison"]["bestDps"]==current["bestDps"], "Incorrect coverage")
                if not second:
                    require(old["visited"]>int(old["domainSize"]) and not old["domainExhausted"],
                            "No preview overcount")
            print("PASS",name,current["scored"],current["bestDps"]["gain"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--verify",metavar="REVISION")
    args=parser.parse_args()
    if args.verify:
        verify(args.folder,args.verify)
    else:
        capture(args.folder)
