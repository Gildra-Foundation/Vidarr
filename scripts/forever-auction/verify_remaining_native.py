"""Screen the bundled native catalog. A matching item ID does not imply matching effects."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer, paired
from inventory import FOREVERSIMS
from native_justice import PATCH
from native_loot import catalog_data, NATIVE_SLOTS
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls
from verify_remaining_effects import pool


def run(database,bundle,diagnostic,remaining,report,iterations):
    catalog = MarketCatalog.load(database)
    sources = pool(remaining,catalog)
    for folder in (bundle,diagnostic):
        require((folder/"FOREVERSIMS-REVISION").read_text().strip()==FOREVERSIMS,"Unknown native revision")
    require((bundle/"JUSTICE-REVISION").read_text().strip()==PATCH,"Unknown native patch")
    items = json.loads((bundle/"data/items.json").read_bytes())["items"]
    present = {i["id"]:i for i in items if i["id"] in sources}
    require(all(i["name"]==catalog.items[k]["name"] for k,i in present.items()),"Mismatched identities")
    require(not any(i["id"] in sources for i in json.loads(
        (bundle/"data/engine-items-extra.json").read_bytes())["items"]),"Unexamined native overrides")
    with report.open("x") as stream:
        def emit(row):
            stream.write(json.dumps(row,separators=(",",":"),allow_nan=False)+"\n")
            stream.flush()
        emit(dict(native=FOREVERSIMS,patch=PATCH,catalog=CATALOG_SHA256,iterations=iterations,
                  present={k:digest(i) for k,i in present.items()},missing=sorted(sources.keys()-present.keys())))
        for spec,(engine,profile,original,player) in controls(bundle,catalog):
            if spec.endswith("-orc-control"):
                continue
            profile.update(iterations=iterations,seed=3241701,duration=120)
            # Changing other equipped effects would contaminate the paired difference.
            ids = present.keys()-set(original.values())
            rows = [present[i] | dict(effects=[]) for i in sorted(ids)]
            with (catalog_data(bundle,"spec",ids,rows) as stripped,
                  Scorer(bundle) as direct,Scorer(diagnostic,bundle/"data") as probe,
                  Scorer(bundle,stripped) as alternate):
                for ident in sorted(present):
                    for index in player.eligible_slots(catalog.items[ident]):
                        slot = NATIVE_SLOTS[index]
                        info = dict(spec=spec,id=ident,slot=slot)
                        if ident not in ids or slot not in present[ident]["equipSlots"]:
                            emit(info | dict(excluded="already equipped" if ident not in ids else "slot mismatch"))
                            continue
                        gear = original | {slot:ident}
                        if index==14 and catalog.items[ident].get("handType")==4 and gear.get("off_hand"):
                            gear["off_hand"] = 0
                        if not EquipLimits(catalog.items).valid(gear):
                            emit(info | dict(excluded="invalid loadout"))
                            continue
                        trial = with_gear(engine,profile,gear)
                        try:
                            actual = direct.score(engine,trial)
                            check = probe.score(engine,trial)
                            changed = alternate.score(engine,trial)
                        except ValueError as exc:
                            emit(info | dict(excluded="engine rejected",reason=str(exc)[:180]))
                            continue
                        state = check.pop("placement")
                        check.pop("attempts")
                        check.pop("starts")
                        if check!=actual or not (state==gear if engine=="paladin" else
                                                  state["ids"]==[i for i in gear.values() if i]):
                            emit(info | dict(excluded="different gear or replay"))
                            continue
                        require(min(actual["scores"]+changed["scores"])>0,"Invalid samples")
                        emit(info | dict(trial=digest(trial),full=digest(actual["scores"]),
                             stripped=digest(changed["scores"]),placement=digest(state),
                             effectCount=len(present[ident].get("effects") or []),
                             unresolvedChanged=actual.get("unresolved")!=changed.get("unresolved"),
                             **paired(changed["scores"],actual["scores"],1)))
            print(spec,flush=True)
    print("PASS",flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","diagnostic","remaining","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--iterations",type=int,choices=(32,96,750),default=32)
    run(**vars(parser.parse_args()))
