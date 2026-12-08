"""DEV-only bag quantity and uniqueness controls on the two empty ring slots."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from verify_dev_gear import demos, run, require


def verify(out):
    profile=deepcopy(demos()["mage-fire"])
    player=profile["raid"]["parties"][0]["players"][0]
    player["name"]="Control"
    player["equipment"]["items"][10:12]=[{},{}]
    controls=[[{"id":19147}],[{"id":19147},{"id":19147}],
              [{"id":11118,"random_suffix":13089},{"id":11118,"random_suffix":13093}]]
    rows=[]
    for items,expected in zip(controls,[1,2,1],strict=True):
        bag=dict(format="wowsims-bags",edition="forever",name="Control",confirmed=True,export=dict(items=items))
        job=run(dict(profile=profile,source="loot",locations=["uldaman"],mode="full",slots=[10,11],inventory=bag))
        winner=job["bestDps"]
        changes=winner["changes"]
        require(job["manualBags"] and job["inventoryCount"]==len(items) and job["inventorySkipped"]==0 and
                job["domainExhausted"] and job["visited"]==int(job["domainSize"]) and not job["randomProperties"],
                "Unexpected inventory or incomplete domain")
        require(len(changes)==expected and len({c["slot"] for c in changes})==expected and
                all(c["slot"] in ("Finger1","Finger2") and not c["oldItem"] and c["item"]["id"]==items[0]["id"]
                    and c["acquisition"]=="owned" and not c.get("sources") for c in changes)
                and not winner["lots"] and not winner["purchases"] and winner["copper"]==0
                and winner["gain"]>1.96*winner["gainStandardError"]>=0,"Copy reused, wrong origin or missing upgrade")
        row={key:job[key] for key in ("revision","engineRevision","inventoryCount","inventorySkipped","manualBags",
                                      "baselineDps","bestDps","domainSize","visited","scored","simulationFights",
                                      "domainExhausted","randomProperties","source","locations","mode","slots")}
        rows.append(dict(items=items,**row))
        print(items,len(changes),winner["gain"],flush=True)
    require(rows[1]["bestDps"]["gain"]>rows[0]["bestDps"]["gain"],"Second copy did not improve gear")
    (out/"forever-bag-copies.json").write_text(json.dumps(rows,indent=2)+"\n")
    print("PASS")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    verify(parser.parse_args().out)
