"""Measure the optional Eye build with and without Murloc family and with the effect removed."""
import argparse
from copy import deepcopy
import json
from math import isclose
from pathlib import Path
from statistics import mean
import subprocess

from calibrate import digest,paired
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls
from verify_utility import primary


def run(binary, request):
    p=subprocess.run([binary],input=json.dumps(request)+"\n",text=True,capture_output=True,timeout=180,check=True)
    scores=json.loads(p.stdout)["scores"]
    require(len(scores)==request["simOptions"]["iterations"] and min(scores)>0,"Incomplete trials")
    return scores, json.loads(p.stderr) if p.stderr else None


def meter(events):
    rows = [a for a in events["actions"] or [] if a["id"]["RawId"].get("SpellId")==1292675]
    require(len(rows)==1,"Missing or duplicated Eye effect")
    targets=rows[0]["targets"]
    require(all(t.get("unit_index",0)==0 or not t.get("damage") for t in targets),"Wrong target")
    r,=[t for t in targets if t.get("unit_index",0)==0]
    casts=sum(r.get(k,0) for k in ("hits","crits","misses"))
    require(casts>0 and r["damage"]>0 and not r.get("ticks") and not r.get("crit_ticks"),"Bad Eye damage")
    return dict(casts=casts,damage=r["damage"],crits=r.get("crits",0),misses=r.get("misses",0))


def verify(database, bundle, reference, live, output):
    c=MarketCatalog.load(database)
    output.mkdir(exist_ok=True,parents=True)
    rows=[]
    for spec,(_,_,_,player) in controls(bundle,c):
        if "control" in spec:
            continue
        q=primary(player,13,273840)
        q["simOptions"]["iterations"]=750 if spec=="mage-fire" else 96
        plain=deepcopy(q)
        plain["raid"]["parties"][0]["players"][0]["equipment"]["items"][13]["id"]+=82000000
        before,_=run(live/"score",q)
        stripped,_=run(reference/"score-pair-effect",plain)
        require(before==stripped,"Live scorer has an unexpected Eye effect")
        after,_=run(reference/"score-pair",q)
        checked,events=run(reference/"score-pair-batch",q)
        require(after==checked and before!=after,"Missing effect or counter drift")
        observed=meter(events)
        control=deepcopy(q)
        control["encounter"]["targets"][0].update(mobType="MobTypeHumanoid")
        murloc=deepcopy(control)
        murloc["encounter"]["targets"][0]["creatureFamily"]="CreatureFamilyMurloc"
        standard,e=run(reference/"score-pair-batch",control)
        special,f=run(reference/"score-pair-batch",murloc)
        a,b=meter(e),meter(f)
        require(a["casts"]==b["casts"] and a["misses"]==b["misses"] and a["crits"]==b["crits"]
                and isclose(4*a["damage"],b["damage"]), "Incorrect family multiplier")
        result=dict(spec=spec,samples=len(after),item=digest(c.items[273840]),trial=digest(q),
                    before=digest(before),after=digest(after),baseline=mean(before),dps=mean(after),
                    observed=observed,humanoid=a,murloc=b,**paired(before,after,1))
        (output/(spec+".json")).write_text(json.dumps(result,indent=2)+"\n")
        rows.append(result)
        print(spec, observed["casts"],result["dpsPerUnit"], flush=True)
    require(len(rows)==9,"Missing class")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","reference","live","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    verify(**vars(parser.parse_args()))
