"""Compare exact item effects with clean clones and independently inject native stats."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from statistics import mean

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer, SLOTS
from loot_sources import locations
from native_justice import PATCH
from native_loot import NATIVE_SLOTS, catalog_data, validate_set_change
from native_regen import REVISIONS
from native_stationary import EFFECTS, project
from native_utility import ENCOUNTER
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data
from verify_utility import primary


def run(database,bundle,reference,probe,report,specs,*,effects=EFFECTS,convert=project,excluded=(),vacant=None,statless=()):
    for folder in (bundle,probe):
        require((folder/"FOREVERSIMS-REVISION").read_text().strip()==REVISIONS["native"],"Wrong native revision")
    require((bundle/"JUSTICE-REVISION").read_text().strip()==PATCH and
            (reference/"WOWSIMS-REVISION").read_text().strip()==REVISIONS["reference"],"Different builds")
    catalog = MarketCatalog.load(database)
    rows,skipped = [],[]
    with Reference(reference/"score") as direct, Reference(reference/"score-effect") as stripped:
        for spec,(engine,profile,original,player) in controls(bundle,catalog):
            if spec not in specs:
                continue
            profile.update(iterations=750,duration=120,seed=3241701)
            if vacant and spec in vacant:
                slot = vacant[spec]
                require(original.get(slot), "Expected an occupied control before removing the slot")
                original = original | {slot:0}
            for ident in effects:
                item = catalog.items[ident]
                sources = sorted([k,d["npcId"]] for k,z in locations().items() for d in z["drops"] if d["id"]==ident)
                require(sources,"No loot source")
                for index in player.eligible_slots(item):
                    slot = NATIVE_SLOTS[index]
                    if vacant and spec in vacant:
                        require(slot==vacant[spec], "Different control slot")
                    if (spec,ident,slot) in excluded:
                        skipped.append([spec,ident,slot,"Separate bonus armor channel"])
                        continue
                    require(ident not in original.values() and EquipLimits(catalog.items).valid(original | {slot:ident}),
                            "Invalid native control")
                    try:
                        gear = validate_set_change(catalog,original,{slot:ident})
                    except ValueError as exc:
                        skipped.append([spec,ident,slot,str(exc)])
                        continue
                    row = convert(catalog,ident,engine,spec,slot,gear)
                    q = primary(player,index,ident)
                    q["simOptions"].update(iterations=750)
                    clone = deepcopy(q)
                    clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][index]["id"] += 82000000
                    left = direct.score(q)
                    right = stripped.score(clone)
                    require(left==right and min(left)>0 and len(left)==750,"Effect changed primary scores")
                    trial = with_gear(engine,profile,original | {slot:row["id"]})
                    with (catalog_data(bundle,engine,{ident},[row]) as data,
                          neutral_data(data,{row["id"]}) as blank,
                          Scorer(bundle,data) as scorer,Scorer(probe,data) as diagnostic,Scorer(bundle,blank) as neutral):
                        actual = scorer.score(engine,trial)
                        observed = diagnostic.score(engine,trial)
                        force = observed.pop("force",None)
                        if force is not None:
                            require(len(force)==750 and all(trigger is None for _,trigger in force),
                                    "Unexpected Force Imbued proc")
                        state = observed.pop("placement")
                        starts,attempts = observed.pop("starts"),observed.pop("attempts")
                        expected = original | {slot:row["id"]}
                        require(state==expected if engine=="paladin" else state["ids"]==[x for x in expected.values() if x],
                                "Wrong native placement")
                        key = slot if engine=="paladin" else SLOTS[slot]
                        if ident in statless:
                            require(not row["stats"],"Permanent stats on an active-only item")
                            vacant_trial = with_gear(engine,profile,original | {slot:0})
                            injected = neutral.score(engine,vacant_trial)
                        else:
                            injected = neutral.score(engine,trial,dict(slot=key,changes=row["stats"]))
                        require(actual==observed==injected and len(actual["scores"])==750 and min(actual["scores"])>0,
                                "Different native scores")
                    rows.append(dict(spec=spec,id=ident,slot=slot,item=digest(item),sources=sources,effects=effects[ident],
                                     row=digest(row),trial=digest(trial),after=digest(actual),injected=digest(injected),
                                     diagnostic=digest(observed),primary=digest(left),stripped=digest(right),
                                     primaryDps=mean(left),nativeDps=mean(actual["scores"]),samples=len(left),
                                     nativeSamples=len(actual["scores"]),starts=starts,attempts=attempts))
                    print(spec,ident,slot,flush=True)
    report.write_text(json.dumps(dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER,rows=rows,skipped=skipped),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","reference","probe","report"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--specs",nargs="+",required=True)
    run(**vars(parser.parse_args()))
