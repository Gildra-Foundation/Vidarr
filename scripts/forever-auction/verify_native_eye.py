"""Reconcile the Eye on the fire mage against the unmodified slot and an instrumented engine."""
import argparse
import json
import os
from pathlib import Path
from statistics import mean

from auctions import with_gear
from calibrate import digest, Scorer
from native_loot import catalog_data, validate_set_change
from variants import MarketCatalog
from verify_dev_gear import require
from verify_effect_components import project
from verify_native_drops import controls

EYE=273840
MARKER="Equip: Cursed Murloc Eye (1292674)"


def check_actions(actions):
    spells = ("Fireball","Pyroblast","Scorch")
    allowed = {*spells,"Combustion","Ignite","Item - Robe of the Archmage","Item - Cursed Murloc Eye"}
    require(set(actions)==allowed, "Unexpected spell profile")
    casts,hits,damage=actions["Item - Cursed Murloc Eye"]
    completed=sum(actions[k][0] for k in spells)
    direct=actions["Scorch"][1]
    require(direct>0 and direct<=casts<=completed and casts < sum(actions[k][1] for k in spells)
            and 0<hits<=casts and damage>0 and actions["Ignite"][1]>0, "Invalid direct-hit count")
    return casts,hits,damage


def verify(database,bundle,probe,previous,reference,output):
    os.environ["FOREVER_COUNT_ACTIONS"]="1"
    spec,slot="mage-fire","trinket2"
    prev=json.loads(previous.read_bytes())
    ref=json.loads(reference.read_bytes())
    catalog=MarketCatalog.load(database)
    engine,base,original,_=dict(controls(bundle,catalog))[spec]
    gear=validate_set_change(catalog,original|{slot:0},{slot:EYE})
    trial=with_gear(engine,base|dict(iterations=750,duration=120,seed=3241701),gear)
    row=project(catalog,EYE,engine,spec,slot,gear)
    require(ref["before"]==prev["primary"]==prev["stripped"] and ref["trial"]==prev["request"]
            and ref["item"]==prev["item"]==digest(catalog.items[EYE]) and ref["samples"]==750
            and ref["before"]!=ref["after"] and prev["native"]["row"]==digest(row)
            and prev["native"]["trial"]==digest(trial),"Changed baseline")
    with catalog_data(bundle,engine,{EYE},[row]) as data, Scorer(bundle,data) as direct:
        blank=direct.score(engine,trial)
        require(digest(blank)==prev["native"]["after"],"Changed stat-only score")
    row["effects"]=[MARKER]
    with catalog_data(bundle,engine,{EYE},[row]) as data, Scorer(bundle,data) as direct, Scorer(probe,data) as meter:
        actual=direct.score(engine,trial)
        observed=meter.score(engine,trial)
        actions=observed.pop("actions")
        require(observed.pop("starts")==750 and observed.pop("attempts")==0 and
                observed.pop("placement")["ids"]==[x for x in gear.values() if x] and
                all(not any(r) for k in ("timed","caster") for r in observed.pop(k)) and observed==actual
                and len(actual["scores"])==750 and actual["stats"]==blank["stats"]
                and actual["unresolved"]==blank["unresolved"],"Changed rotation, stats, or counters")
    casts,hits,damage=check_actions(actions)
    delta=mean(actual["scores"])-mean(blank["scores"])
    result=dict(spec=spec,slot=slot,id=EYE,item=ref["item"],trial=digest(trial),row=digest(row),after=digest(actual),
                actions=actions,casts=casts,hits=hits,damage=damage,delta=delta)
    output.write_text(json.dumps(result,indent=2)+"\n")
    print(casts,hits,damage,delta)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","probe","previous","reference","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    verify(**vars(parser.parse_args()))
