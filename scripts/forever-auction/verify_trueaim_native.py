"""Verify the ranged damage channel against a separate min/max damage perturbation."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer, SLOTS
from inventory import FOREVERSIMS
from native_justice import PATCH
from native_loot import catalog_data
from native_regen import REVISIONS
from native_trueaim import HUNTER, SHAMAN, ITEM, project
from native_utility import ENCOUNTER
from verify_dev_gear import require
from verify_native_drops import controls
from variants import MarketCatalog

PRIMARY = "1a43261dc48f62f7b694ef4f7049c217e90c2cb838a800289d33201268675e02"


def observe(probe,trial,gear,actual):
    check = probe.score("spec",trial)
    starts,attempts = check.pop("starts"),check.pop("attempts")
    state = check.pop("placement")
    require(starts==750 and check==actual and state["ids"]==[v for v in gear.values() if v],
            "Diagnostic changed equipment or scores")
    return attempts


def measure(database,bundle,melee,ranged,primary,report):
    require(hashlib.sha256(primary.read_bytes()).hexdigest()==PRIMARY,"Wrong primary data")
    for folder in (bundle,melee,ranged):
        require((folder/"FOREVERSIMS-REVISION").read_text().strip()==FOREVERSIMS,"Unknown simulator")
    require((bundle/"JUSTICE-REVISION").read_text().strip()==PATCH,"Wrong native build")
    catalog = MarketCatalog.load(database)
    raw = json.loads((bundle/"data/items.json").read_bytes())["items"]
    presets = dict(controls(bundle,catalog))
    rows = []
    for spec in (HUNTER,SHAMAN):
        engine,profile,original,player = presets[spec]
        gear = original | dict(hands=ITEM)
        require(engine=="spec" and EquipLimits(catalog.items).valid(gear)
                and digest(player.request["encounter"])==ENCOUNTER,"Different preset")
        profile.update(iterations=750,seed=3241701,duration=120)
        trial = with_gear(engine,profile,gear)
        control = with_gear(engine,profile,gear | dict(hands=0))
        row = project(catalog,spec,gear)
        alternate = deepcopy(row)
        if spec==HUNTER:
            require(gear["ranged"]==18836,"Changed ranged item")
            bow = deepcopy(next(x for x in raw if x["id"]==18836))
            bow["weaponDamageMin"] += 1
            bow["weaponDamageMax"] += 1
            alternate["stats"].pop("rangedDamage")
            variants = [alternate,bow]
        else:
            alternate["stats"].pop("rangedHit")
            variants = [alternate]
        with (catalog_data(bundle,engine,{ITEM},[row]) as data,
              catalog_data(bundle,engine,{ITEM},[row | dict(stats={})]) as neutral,
              catalog_data(bundle,engine,{r["id"] for r in variants},variants) as other,
              Scorer(bundle,data) as direct, Scorer(melee,data) as close, Scorer(ranged,data) as remote,
              Scorer(bundle,neutral) as injected, Scorer(bundle,other) as independent,
              Scorer(bundle,bundle/"data") as legacy):
            before = direct.score(engine,control)
            actual = direct.score(engine,trial)
            attempts = observe(close,trial,gear,actual)
            shots = observe(remote,trial,gear,actual)
            require(attempts==0 and (shots>0)==(spec==HUNTER),"Unexpected attacks")
            restored = injected.score(engine,trial,dict(slot=SLOTS["hands"],changes=row["stats"]))
            cross = independent.score(engine,trial)
            old = legacy.score(engine,trial)
            require(actual==restored and actual["scores"]==cross["scores"] and len(actual["scores"])==750
                    and min(actual["scores"])>0,"Different stat replay")
            rows.append(dict(spec=spec,id=ITEM,item=digest(catalog.items[ITEM]),row=digest(row),trial=digest(trial),
                before=digest(before),after=digest(actual),restored=digest(restored),stats=row["stats"],
                melee=attempts,ranged=shots,iterations=750,samples=digest(actual["scores"]),cross=digest(cross["scores"]),
                legacyDps=sum(old["scores"])/750,dps=sum(actual["scores"])/750,baseline=sum(before["scores"])/750))
            print(spec,shots,rows[-1]["legacyDps"],rows[-1]["dps"],flush=True)
    report.write_text(json.dumps(dict(**REVISIONS,patch=PATCH,primary=PRIMARY,encounter=ENCOUNTER,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","melee","ranged","primary","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
