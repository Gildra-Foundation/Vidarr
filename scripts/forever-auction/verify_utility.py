"""Compare complete WoWSims items to fresh effect-free IDs and replay native stats."""
import argparse
from copy import deepcopy
import json
import re
from pathlib import Path
from statistics import mean

from auctions import EquipLimits, with_gear
from calibrate import Scorer, SLOTS, digest
from loot_sources import locations
from market_jobs import import_request
from native_loot import NATIVE_SLOTS, catalog_data, validate_set_change
from native_regen import REVISIONS
from native_utility import ADDITIONAL, ENCOUNTER, SPELLS, project
from player_gear import PlayerGear
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data
from verify_native_hands import check_state


def primary(player, index, ident):
    q = import_request(deepcopy(player.request))
    require(digest(q["encounter"])==ENCOUNTER, "Different raid target")
    q["simOptions"] = dict(iterations=96, randomSeed="3241701", useLabeledRands=True)
    pack = q["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    pack[index] = {"id":ident}
    equipped = PlayerGear(q, player.catalog)
    require(equipped.valid(equipped.original), "Illegal primary placement")
    return q


def placements(catalog, spec, engine, original, player, skipped, items=SPELLS):
    for ident in items:
        for index in player.eligible_slots(catalog.items[ident]):
            slot = NATIVE_SLOTS[index]
            try:
                require(ident not in original.values() and EquipLimits(catalog.items).valid(original | {slot:ident}),
                        "Incompatible native control")
                trial = validate_set_change(catalog,original,{slot:ident})
                row = project(catalog,ident,engine,spec,slot,trial)
                q = primary(player,index,ident)
            except ValueError as exc:
                skipped.append([spec,ident,slot,str(exc)])
                continue
            yield ident, index, slot, row, q


def verify(database, bundle, control, reference, report, specs, additional=False):
    for folder in (bundle,control):
        require((folder/"FOREVERSIMS-REVISION").read_text().strip()==REVISIONS["native"], "Wrong native revision")
    require((reference/"WOWSIMS-REVISION").read_text().strip()==REVISIONS["reference"], "Wrong primary revision")
    catalog = MarketCatalog.load(database)
    require(SPELLS.keys()<={d["id"] for z in locations().values() for d in z["drops"]}, "Missing source")
    rows, skipped = [], []
    selected = ADDITIONAL if additional else SPELLS
    with Reference(reference/"score") as direct, Reference(reference/"score-utility") as stripped:
        for spec,(engine,profile,original,player) in controls(bundle,catalog):
            if spec.endswith("-orc-control") or (specs and spec not in specs):
                continue
            profile.update(iterations=750, duration=120, seed=3241701)
            group = list(placements(catalog,spec,engine,original,player,skipped,selected))
            items = {i:row for i,_,_,row,_ in group}
            print(spec,len(group),flush=True)
            with (catalog_data(bundle,engine,set(items),list(items.values())) as data,
                  neutral_data(data,{r["id"] for r in items.values()}) as blank,
                  Scorer(control,data) as diagnostic, Scorer(bundle,blank) as probe):
                for ident,index,slot,row,q in group:
                    stripped_q = deepcopy(q)
                    stripped_q["raid"]["parties"][0]["players"][0]["equipment"]["items"][index]["id"] += 80000000
                    left = direct.score(q)
                    right = stripped.score(stripped_q)
                    require(left==right and min(left)>0, f"Effect changed primary scores for {spec} {ident}")
                    gear = original | {slot:row["id"]}
                    trial = with_gear(engine,profile,gear)
                    try:
                        observed = diagnostic.score(engine,trial)
                    except ValueError as exc:
                        # Some native class presets impose stricter gear rules.
                        if not re.fullmatch(rf"Item {ident} cannot be equipped in (Main|Off) Hand by [A-Za-z ]+\.",str(exc)):
                            raise
                        skipped.append([spec,ident,slot,str(exc)])
                        print("REJECT", skipped[-1], flush=True)
                        continue
                    starts, losses = observed.pop("starts"), observed.pop("losses")
                    key = slot if engine=="paladin" else SLOTS[slot]
                    if row["stats"]:
                        actual = probe.score(engine,trial,dict(slot=key,changes=row["stats"]))
                    else:
                        # Runeblade has a damage range and speed but no stat vector.
                        # check_state below verifies both against the source equipment.
                        require(ident==13505 and slot=="main_hand" and
                                "stats" not in catalog.items[ident]["scalingOptions"]["0"],
                                "Unexpected empty stat vector")
                        actual = probe.score(engine,trial)
                    if index>=14:
                        check_state(engine,gear,slot,row,catalog.items[ident],actual,observed)
                    else:
                        state = observed.pop("placement")
                        require(state==gear if engine=="paladin" else state["ids"]==[x for x in gear.values() if x],
                                "Different native gear")
                    require(starts==len(actual["scores"])==750 and actual==observed and min(actual["scores"])>0,
                            "Different native placement or trial")
                    rows.append(dict(spec=spec,id=ident,slot=slot,spell=SPELLS[ident],item=digest(catalog.items[ident]),
                                     row=digest(row),trial=digest(trial),primary=digest(left),stripped=digest(right),
                                     samples=len(left),nativeSamples=starts,losses=losses,direct=digest(observed),
                                     probe=digest(actual),primaryDps=mean(left),nativeDps=mean(actual["scores"])))
                    print(ident,slot,len(left),starts,flush=True)
    report.write_text(json.dumps(dict(**REVISIONS,encounter=ENCOUNTER,rows=rows,skipped=skipped),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","control","reference","report"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--specs",nargs="*")
    parser.add_argument("--additional",action="store_true",help="Run just the second set of passive controls")
    verify(**vars(parser.parse_args()))
