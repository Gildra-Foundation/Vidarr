"""Measure four defensive effects and separate armor channels on all nine damage profiles."""
import argparse
from copy import copy, deepcopy
import json
from pathlib import Path
import subprocess

from calibrate import digest, Scorer, SLOTS
from market_jobs import demos
from native_armor import ARMOR, BONUS
from native_loot import NATIVE_SLOTS, passive_row
from native_regen import REVISIONS
from reference_calibrate import Reference, perturb
from variants import MarketCatalog
from verify_bonus_armor import read_stats
from verify_dev_gear import require
from verify_native_drops import controls
from verify_stationary import run
from verify_utility import primary
from verify_separate_armor import SPECS as SEPARATE

EFFECTS = {11669:(15438,),13955:(1298231,),18351:(1292692,),11810:(15595,)}


def projection(catalog, ident, engine, spec, slot, gear):
    plain = copy(catalog)
    item = deepcopy(catalog.items[ident])
    del item["itemEffects"]
    item.pop("procRate", None)
    stats = item["scalingOptions"]["0"]["stats"]
    if str(BONUS) in stats:
        bonus = stats.pop(str(BONUS))
        if spec not in SEPARATE:
            stats[str(ARMOR)] = stats.get(str(ARMOR), 0) + bonus
    plain.items = catalog.items | {ident:item}
    return passive_row(plain, ident, engine, gear.values(), spec=spec, slot=slot)


def channels(database, bundle, stats, output, *, effects=EFFECTS, specs=None, slot_index=None, expected=22):
    catalog = MarketCatalog.load(database)
    require((stats/"WOWSIMS-REVISION").read_text().strip()==REVISIONS["reference"], "Wrong stats engine")
    rows = []
    with (Scorer(bundle) as scorer, subprocess.Popen([stats/"stats"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, text=True) as proc):
        try:
            for spec, (engine, control, _, player) in controls(bundle, catalog):
                if spec not in (demos() if specs is None else specs):
                    continue
                control.update(iterations=2, duration=120, seed=3241701)
                base = scorer.score(engine,control)["stats"]["armor"]
                for ident in effects:
                    amount = catalog.items[ident]["scalingOptions"]["0"]["stats"].get(str(BONUS))
                    if not amount:
                        continue
                    for index in player.eligible_slots(catalog.items[ident]):
                        if slot_index is not None and index!=slot_index:
                            continue
                        q = primary(player, index, ident)
                        slot = NATIVE_SLOTS[index]
                        change = dict(slot=slot if engine=="paladin" else SLOTS[slot],stat="armor",amount=amount)
                        native = scorer.score(engine,control,change)["stats"]["armor"] - base
                        full, removed, ordinary = [read_stats(proc,v) for v in
                            (q,perturb(q,BONUS,-amount,index),perturb(q,ARMOR,-amount,index))]
                        bonus = full[ARMOR]-removed[ARMOR]
                        armor = full[ARMOR]-ordinary[ARMOR]
                        require(abs(full[BONUS]-removed[BONUS]-armor)<1e-8 and abs(armor-native)<1e-8
                                and (bonus==0 or abs(armor-bonus)<1e-8), "Unexplained armor conversion")
                        rows.append(dict(spec=spec,id=ident,slot=slot,amount=amount,bonus=bonus,field=full[BONUS]-removed[BONUS],
                                         armor=armor,native=native,request=digest(q)))
        finally:
            proc.stdin.close()
    require(proc.returncode==0 and len(rows)==expected, "Incomplete armor controls")
    output.write_text(json.dumps(rows,indent=2)+"\n")
    return {(r["spec"],r["id"],r["slot"]) for r in rows if not r["bonus"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","reference","probe","stats","folder"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--separate", action="store_true")
    args = vars(parser.parse_args())
    separate = args.pop("separate")
    folder = args.pop("folder")
    excluded = channels(args["database"], args["bundle"], args.pop("stats"),
                        folder/("separate-channels.json" if separate else "channels.json"))
    require(excluded=={(s,11669,k) for s in SEPARATE for k in ("finger1","finger2")},
            "Changed separate armor domain")
    if separate:
        catalog = MarketCatalog.load(args["database"])
        results = []
        with Reference(args["reference"]/"score") as direct:
            for spec, (_, _, _, player) in controls(args["bundle"],catalog):
                if spec not in SEPARATE:
                    continue
                for index in player.eligible_slots(catalog.items[11669]):
                    q = primary(player, index, 11669)
                    q["simOptions"]["iterations"] = 750
                    full = direct.score(q)
                    removed = direct.score(perturb(q,BONUS,-60,index))
                    require(len(full)==750 and full==removed, "Separate armor changed damage")
                    results.append(dict(spec=spec,slot=NATIVE_SLOTS[index],full=digest(full),removed=digest(removed)))
        (folder/"no-bonus.json").write_text(json.dumps(results,indent=2)+"\n")
        run(**args, report=folder/"separate.json", specs=SEPARATE,
            effects={11669:EFFECTS[11669]}, convert=projection)
    else:
        run(**args, report=folder/"proof.json", specs=demos(), effects=EFFECTS, convert=projection,
            excluded=excluded)
