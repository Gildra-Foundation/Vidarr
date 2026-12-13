"""Verify current empty raids cannot enter DEV searches, even next to a real dungeon."""
import argparse
import json
from pathlib import Path
import sys
from urllib.error import HTTPError

sys.path.insert(0,str(Path(__file__).resolve().with_name("forever-auction")))
from verify_armor_swaps import control
from verify_dev_gear import ORIGIN, check, read, require, run, session

RAIDS=["barrow-deeps","hyjal-summit","onyxias-lair"]
DUNGEON="scholomance"


def verify():
    owner=session()
    options=read(owner)
    raids=[s for s in options["locations"] if s["kind"]=="raid"]
    require(sorted(s["id"] for s in raids)==RAIDS and
            all(s["count"]==s["randomCount"]==0 for s in raids),"Review changed raid evidence")
    require(not options.get("latest") and not options["saved"],"Unexpected initial guest state")
    refusals=[]
    controls=[]
    for mode in ("loot","combined"):
        body=dict(profile=control("mage-fire",5),source=mode,mode="full",slots=[5])
        if mode=="combined":
            body.update(house=111,budgetGold=0)
        # Every field except the locations is identical to a successful real search.
        for raid in RAIDS:
            for ids in ([raid],[DUNGEON,raid],[raid,DUNGEON]):
                try:
                    read(owner,body=body|dict(locations=ids))
                except HTTPError as exc:
                    with exc:
                        reason=json.load(exc).get("error")
                    require(exc.code==400 and reason=="Select verified Forever locations",
                            "Rejected for a different reason")
                    refusals.append(dict(source=mode,locations=ids,status=exc.code,reason=reason))
                else:
                    raise RuntimeError("Unverified raid entered the search queue")
        state=read(owner)
        require(not state.get("latest") and not state["saved"],"Rejected requests left a job")
        job=run(body|dict(locations=[DUNGEON]))
        w=job["bestDps"]
        check(w,job)
        change,=w["changes"]
        require(job["mode"]=="full" and job["domainExhausted"] and job["budgetCopper"]==0
                and w["copper"]==0 and not w["purchases"] and not w["lots"]
                and change["slot"]=="Wrist" and change["item"]=={"id":14629} and change["oldItem"]=={}
                and change["acquisition"]=="loot" and all(s["kind"]=="dungeon" and s["location"]==DUNGEON
                    for s in change["sources"]),"Invalid positive control")
        controls.append({k:job[k] for k in ("source","revision","engineRevision","locations","mode","slots",
                        "domainExhausted","budgetCopper","scored","baselineDps","bestDps")})
        print(mode,len(refusals),w["gain"],flush=True)
    require(controls[0]|{"source":"combined"}==controls[1],"Same zero-budget dungeon search changed")
    return dict(origin=ORIGIN,raids=raids,refusals=refusals,controls=controls,createdByRefusals=0)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports",type=Path)
    folder=parser.parse_args().reports
    result=verify()
    (folder/"forever-raid-guard.json").write_text(json.dumps(result,indent=2)+"\n")
    print("PASS")
