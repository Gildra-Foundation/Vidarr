"""Reproduce the two native event controls and the normal and orc reference targets."""
import argparse
from copy import deepcopy
import json
from math import isclose, sqrt
from pathlib import Path
from statistics import mean
import subprocess

from auctions import with_gear
from calibrate import digest, Scorer
from native_lash import ITEM, project, validate, TRIAL, RESULT
from native_loot import catalog_data, compare
from player_gear import SLOTS
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_active_search import body
from verify_dev_gear import require
from verify_ironweave_ranking import inputs
from verify_native_drops import controls
from verify_utility import primary

SPEC = "rogue-combat"


def reference_trials(bundle,ref,player):
    rows = []
    with (Reference(bundle/"score") as direct, Reference(ref/"score-pair-effect") as stripped,
          subprocess.Popen([ref/"score-pair-defense"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE,text=True) as proc):
        try:
            for family in (None,10):
                q = primary(player,13,ITEM)
                q["simOptions"].update(iterations=750)
                if family:
                    q["encounter"]["targets"][0]["creatureFamily"] = family
                proc.stdin.write(json.dumps(q)+"\n")
                proc.stdin.flush()
                answer = json.loads(proc.stdout.readline())
                diag = json.loads(proc.stderr.readline())
                full = direct.score(q)
                clone = deepcopy(q)
                clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][13]["id"] += 82000000
                bare = stripped.score(clone)
                require(len(full)==750 and full==answer["scores"] and full!=bare and diag["damage"]["27655"]>0,
                        "Different live or missing effect")
                rows.append(dict(index=13,family=family,control=diag,after=digest(full),clone=digest(bare),
                                 gain=mean(full)-mean(bare)))
        finally:
            proc.stdin.close()
    require(proc.returncode==0 and rows[0]["clone"]==rows[1]["clone"] and
            isclose(rows[0]["control"]["damage"]["27655"]*3,rows[1]["control"]["damage"]["27655"]),
            "Unexpected family multiplier")
    return rows


def summarize(events):
    require(len(events)==750 and all(row[0] for row in events),"Missing melee counters")
    totals = {k:sum(r[1][k] for r in events if r[1]) for k in ("casts","hits","misses","crits","damage")}
    expected = sum(r[0]["damage"] for r in events)
    variance = sum(r[0]["threat"] for r in events)
    require(variance>0 and totals["casts"]==totals["hits"]+totals["misses"] and
            0<totals["crits"]<totals["hits"] and abs(totals["casts"]-expected)<5*sqrt(variance),
            "Inconsistent proc counts")
    raw = sum(r[0]["hits"] for r in events)/totals["casts"]
    second = sum(r[0]["crits"] for r in events)/totals["casts"]
    require(abs(raw-140)<1 and abs(second-raw**2-28**2/3)<15,"Wrong Flame Lash damage roll")
    return dict(**totals,expected=expected,variance=variance,meanRaw=raw,varianceRaw=second-raw**2)


def run(database,bundle,probe,reference,ref_probe,folder):
    for build in (bundle,probe):
        validate(build)
    catalog = MarketCatalog.load(database)
    engine,profile,original,player = dict(controls(bundle,catalog))[SPEC]
    profile.update(iterations=750,duration=120,seed=3241701)
    folder.mkdir(exist_ok=True,parents=True)
    ref = reference_trials(reference,ref_probe,player)
    (folder/"primary.json").write_text(json.dumps(ref,indent=2))
    rows = []
    for slot in ("trinket2","trinket1"):
        gear = original|{slot:ITEM}
        row = project(catalog,gear,slot)
        trial = with_gear(engine,profile,gear)
        with (catalog_data(bundle,engine,{ITEM},[row]) as data,Scorer(probe,data) as scorer,
              Scorer(bundle,data) as standard):
            actual = scorer.score(engine,trial)
            rolls = actual.pop("lash")
            state = actual.pop("placement")
            starts,attempts = actual.pop("starts"),actual.pop("attempts")
            require(starts==750 and attempts>0 and state["ids"]==[x for x in gear.values() if x]
                    and not actual["unresolved"] and actual==standard.score(engine,trial),"Native control changed")
            if slot=="trinket2":
                require(digest(trial)==TRIAL and digest(actual)==RESULT,"Changed deployed control")
            rows.append(dict(slot=slot,row=row,gear=gear,trial=trial,score=digest(actual),events=rolls,
                             summary=summarize(rolls)))
    (folder/"events.json").write_text(json.dumps(rows))
    player,book = inputs("rogue-combat-13164",catalog,body)
    swap = [dict(slot=SLOTS[13],item={"id":ITEM})]
    result = compare(bundle,SPEC,player,book,swap,empty=True,verify=True)
    require(result["changes"]=={"trinket2":ITEM} and result["emptySlots"]==["trinket2"]
            and result["gain"]>1.96*result["standardError"],"Unexpected vacant result")
    (folder/"preview.json").write_text(json.dumps(result,indent=2))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","probe","reference","ref-probe","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    run(**vars(parser.parse_args()))
