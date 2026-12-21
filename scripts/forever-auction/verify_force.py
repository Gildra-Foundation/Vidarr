"""Measure Force Imbued landed attacks, armor probes, and vacant gloves."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from statistics import mean
import subprocess

from auctions import with_gear
from calibrate import digest, Scorer
from native_force import ITEM, RESULT, TRIAL, project, validate
from native_loot import catalog_data, compare
from player_gear import SLOTS
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import require
from verify_hand_armor import primary as armor_control
from verify_ironweave_ranking import inputs
from verify_native_drops import controls
from verify_rod_pool import capture, measure
from verify_utility import primary

SPEC = "warrior-fury"
CASES = {s:(s,ITEM,6) for s in (SPEC,"paladin-retribution")}


def body(spec):
    return dict(profile=control(spec,6),locations=["dire-maul"],source="loot",mode="full",slots=[6])


def reference_trials(catalog,bundle,reference,probe,stats):
    rows = []
    profiles = dict(controls(bundle,catalog))
    with (Reference(reference/"score") as direct, Reference(probe/"score-pair-effect") as stripped,
          subprocess.Popen([stats/"stats"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as fields,
          subprocess.Popen([probe/"score-pair-defense"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE,text=True) as proc):
        try:
            for spec in CASES:
                player = profiles[spec][3]
                q = primary(player,6,ITEM)
                q["simOptions"].update(iterations=750)
                proc.stdin.write(json.dumps(q)+"\n")
                proc.stdin.flush()
                answer = json.loads(proc.stdout.readline())
                diag = json.loads(proc.stderr.readline())
                full = direct.score(q)
                clone = deepcopy(q)
                clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][6]["id"] += 82000000
                bare = stripped.score(clone)
                armor = armor_control(fields,direct,spec,catalog,ITEM,"hands",80)
                require(len(full)==750 and full==answer["scores"] and full!=bare and diag["damage"]["1302247"]>0
                        and armor["field"]==armor["bonus"]==armor["ordinary"]==80 and
                        digest(full)==armor["fullScores"]==armor["minusBonusScores"]==armor["minusOrdinaryScores"],
                        "Different glove effect or armor")
                rows.append(dict(spec=spec,control=diag,after=digest(full),clone=digest(bare),
                                 gain=mean(full)-mean(bare),armor=armor))
        finally:
            proc.stdin.close()
            fields.stdin.close()
    require(proc.returncode==fields.returncode==0,"Reference worker failed")
    return rows


def run(database,bundle,probe,reference,ref_probe,stats,folder):
    catalog = MarketCatalog.load(database)
    engine,profile,original,player = dict(controls(bundle,catalog))[SPEC]
    for build in (bundle,probe):
        validate(build,original|{"hands":0})
    profile.update(iterations=750,duration=120,seed=3241701)
    gear = original|{"hands":ITEM}
    row = project(catalog,gear)
    trial = with_gear(engine,profile,gear)
    with (catalog_data(bundle,engine,{ITEM},[row]) as data,Scorer(probe,data) as scorer,
          Scorer(bundle,data) as standard):
        actual = scorer.score(engine,trial)
        rolls = actual.pop("force")
        state = actual.pop("placement")
        starts,attempts = actual.pop("starts"),actual.pop("attempts")
        require(starts==len(rolls)==750 and attempts>0 and state["ids"]==[x for x in gear.values() if x]
                and not actual["unresolved"] and actual==standard.score(engine,trial)
                and digest(actual)==RESULT and digest(trial)==TRIAL,"Native glove control changed")
        require(all(a["casts"]==b["casts"]==b["hits"]+b["misses"] and b["damage"]==2*b["hits"]+b["crits"]
                    for a,b in rolls),"Incorrect Force Imbued event")
        events = dict(row=row,gear=gear,trial=trial,score=digest(actual),events=rolls)
    (folder/"events.json").write_text(json.dumps(events))
    player,book = inputs(SPEC,catalog,body)
    swap = [dict(slot=SLOTS[6],item={"id":ITEM})]
    result = compare(bundle,SPEC,player,book,swap,empty=True,verify=True)
    require(result["changes"]=={"hands":ITEM} and result["emptySlots"]==["hands"],"Wrong glove slot")
    (folder/"preview.json").write_text(json.dumps(result,indent=2))
    rows = reference_trials(catalog,bundle,reference,ref_probe,stats)
    (folder/"primary.json").write_text(json.dumps(rows,indent=2))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    for name in ("database","bundle","probe","reference","ref-probe","stats"):
        parser.add_argument("--"+name,type=Path)
    parser.add_argument("--revision")
    parser.add_argument("--rank",action="store_true")
    args = parser.parse_args()
    args.folder.mkdir(exist_ok=True,parents=True)
    if args.revision:
        capture(args.folder,args.revision,cases=CASES,make_body=body)
    elif args.rank:
        measure(args.folder,args.database,args.reference,cases=CASES,make_body=body)
    else:
        run(args.database,args.bundle,args.probe,args.reference,args.ref_probe,args.stats,args.folder)
