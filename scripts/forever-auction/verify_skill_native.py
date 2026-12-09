"""Cross-check each legal skill swap with a separate Rust bonus injection."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import mean

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer, SLOTS
from inventory import FOREVERSIMS
from native_justice import PATCH
from native_loot import catalog_data
from native_skills import ITEMS, project, RANGED_HIT, SKILLS
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls
from verify_native_hands import check_state

PRIMARY = "14b1ae447d85e5d561f68584bfa39529e85d47710f5173d42819d0f18f16af0d"


def measure(source, catalog, preset, bundle, diagnostic, count):
    spec, ident, slot = (source[k] for k in ("spec","id","slot"))
    engine, profile, original, _ = preset
    profile.update(iterations=count, duration=120, seed=3241701)
    item = catalog.items[ident]
    require(digest(item)==source["item"] and ident in ITEMS,"Unexpected item")
    gear = original | {slot:ident}
    require(EquipLimits(catalog.items).valid(gear),"Illegal equipment")
    row = project(catalog,ident,engine,spec,slot,gear)
    equipped = gear | {slot:row["id"]}
    trial = with_gear(engine,profile,equipped)
    key = slot if engine=="paladin" else SLOTS[slot]
    blank = row | dict(stats={},effects=[])
    with (catalog_data(bundle,engine,{ident},[row]) as data,
          catalog_data(bundle,engine,{ident},[blank]) as neutral,
          Scorer(bundle,data) as direct, Scorer(diagnostic,data) as observed,
          Scorer(diagnostic,neutral) as injected):
        actual = direct.score(engine,trial)
        check = observed.score(engine,trial)
        control = trial.copy()
        if ident in SKILLS and engine=="spec":
            control["control_skill"] = SKILLS[ident][1]
        restored = injected.score(engine,control,dict(slot=key,changes=row["stats"]))
        stats = row["stats"].copy()
        stats.pop("rangedHit",None)
        removed = injected.score(engine,trial,dict(slot=key,changes=stats))
    for result in (check,restored,removed):
        require(result.pop("starts")==len(result["scores"])==count and min(result["scores"])>0,
                "Invalid replay")
    require(check.pop("losses")==restored.pop("losses"),"Loss mismatch")
    removed.pop("losses")
    skill = check.pop("skill",None)
    require(skill==restored.pop("skill",None),"Skill map changed")
    old = removed.pop("skill",None)
    for result in (restored,removed):
        placement = result.pop("placement")
        require(placement==equipped if engine=="paladin" else
                placement["ids"]==[x for x in equipped.values() if x],"Different control gear")
    if slot in ("main_hand","off_hand"):
        check_state(engine,equipped,slot,row,item,actual,check)
    else:
        placement = check.pop("placement")
        require(placement==equipped if engine=="paladin" else
                placement["ids"]==[x for x in equipped.values() if x],"Unexpected placement")
    require(actual==check==restored,"Direct and restored scores or stats differ")
    if ident in SKILLS and engine=="spec":
        kind = SKILLS[ident][1]
        bonuses = old["bonuses"].copy()
        bonuses[kind] = bonuses.get(kind,0)+1
        require(skill["bonuses"]==bonuses,"Unexpected skill amount")
    elif ident in RANGED_HIT and engine=="spec":
        require(actual["stats"]["rangedHit"]==removed["stats"].get("rangedHit",0)+1,"Different hit amount")
    else:
        require(actual==removed,"Unexpected effect outside form or attack type")
    return dict(spec=spec,id=ident,slot=slot,item=digest(item),trial=digest(trial),row=digest(row),
                direct=digest(actual),restored=digest(restored),removed=digest(removed),
                skill=skill,withoutSkill=old,starts=count,unresolved=len(actual.get("unresolved",[])),
                nativeDelta=mean(actual["scores"])-mean(removed["scores"]),primaryDelta=source["dpsPerUnit"])


def run(database,bundle,diagnostic,primary,folder,count,part):
    require(hashlib.sha256(primary.read_bytes()).hexdigest()==PRIMARY,"Wrong WoWSims controls")
    for path in (bundle,diagnostic):
        require((path/"FOREVERSIMS-REVISION").read_text().strip()==FOREVERSIMS,"Unknown revision")
    require((bundle/"JUSTICE-REVISION").read_text().strip()==PATCH and
            not (diagnostic/"JUSTICE-REVISION").exists(),"Wrong regular or diagnostic build")
    catalog = MarketCatalog.load(database)
    presets = dict(controls(bundle,catalog))
    folder.mkdir(exist_ok=True,parents=True)
    for n,source in enumerate(json.loads(primary.read_text())["rows"]):
        if part is not None and n%2!=part:
            continue
        name = "{spec}-{id}-{slot}".format(**source)
        print(name,flush=True)
        row = measure(source,catalog,presets[source["spec"]],bundle,diagnostic,count)
        (folder/(name+".json")).write_text(json.dumps(row,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","diagnostic","primary","folder"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--part",type=int,choices=(0,1))
    parser.add_argument("--count",type=int,default=750)
    run(**vars(parser.parse_args()))
