"""Replay the exact DEV controls, including mixed receipts, outside the search worker."""
import argparse
import json
import math
from pathlib import Path
import statistics

from auctions import Buyouts
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import demos, import_request
from native_loot import compare
from player_gear import PlayerGear, SLOTS, Worn
from reference_calibrate import Reference
from variants import MarketCatalog


def neck_ranking(engine, control, player, row, before, after):
    """Enumerate the exact DEV dungeon without the optimizer or its shortlists."""
    book = Buyouts([])
    add_drops(book, row["locations"], player.faction)
    change, = row["bestDps"]["changes"]
    gear = control["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    selected = gear[1]
    scores = []
    try:
        for variant, sources in sorted(book.drops.items()):
            if 1 not in player.eligible_slots(player.catalog.items[variant.base]):
                continue
            trial = list(player.original)
            trial[1] = Worn(variant.base, variant.suffix)
            if not player.valid(trial):
                continue
            gear[1] = variant.equipment()
            if gear[1] == selected:
                if change["sources"] != sources or change["acquisition"] != "loot":
                    raise ValueError("Wrong dungeon provenance")
                samples = after
            else:
                samples = engine.score(control)
            delta = [y-x for x,y in zip(before,samples,strict=True)]
            if len(delta)!=750 or not all(map(math.isfinite, delta)):
                raise ValueError("Invalid dungeon samples")
            gain = statistics.mean(delta)
            error = statistics.stdev(delta)/math.sqrt(len(delta))
            if not math.isfinite(gain) or not math.isfinite(error):
                raise ValueError("Invalid dungeon samples")
            scores.append(dict(item=gear[1],sources=sources,gain=gain,standardError=error))
    finally:
        gear[1] = selected
    # The empty neck is counted as a scored configuration by the worker.
    confirmed = [s for s in scores if s["gain"] > 1.96*s["standardError"]]
    if (not row["domainExhausted"] or len(scores)+1 != row["scored"]
            or row["simulationFights"] != 750*row["scored"] or not confirmed
            or max(confirmed,key=lambda s:s["gain"])["item"] != selected):
        raise ValueError("Different exhaustive dungeon result")
    return scores


def replay(engine, catalog, spec, row, goal):
    control = import_request(demos()[spec])
    control["simOptions"] = dict(iterations=750, randomSeed="3241701", useLabeledRands=True)
    gear = control["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    if row["engineRevision"] != WOWSIMS or row["slots"] != ([1,10] if row["source"]=="combined" else [1]):
        raise ValueError("Unexpected engine or control slots")
    for slot in row["slots"]:
        gear[slot] = {}
    before = engine.score(control)
    winner = row[goal]
    changed = {}
    for swap in winner["changes"]:
        index = SLOTS.index(swap["slot"])
        if index not in row["slots"] or index in changed or swap["oldItem"] != {}:
            raise ValueError("Unexpected slot or original item")
        changed[index] = gear[index] = swap["item"]
    player = PlayerGear(control,catalog)
    if not changed or not player.valid(player.original):
        raise ValueError("Incompatible DEV selection")
    after = engine.score(control)
    delta = [y-x for x,y in zip(before,after,strict=True)]
    values = [statistics.mean(before), statistics.mean(after), statistics.mean(delta),
              statistics.stdev(delta)/math.sqrt(len(delta))]
    actual = [row["baselineDps"],winner["dps"],winner["gain"],winner["gainStandardError"]]
    if len(delta)!=750 or any(not math.isclose(x,y,abs_tol=1e-8,rel_tol=0) for x,y in zip(values,actual,strict=True)):
        raise ValueError(f"{spec} {goal} does not reproduce")
    result = dict(spec=spec,goal=goal,changes=changed,baseline=values[0],dps=values[1],
                  gain=values[2],standardError=values[3])
    if row["source"] == "loot":
        result["neckRanking"] = neck_ranking(engine, control, player, row, before, after)
    return result


def verify(database, reference, native, reports):
    catalog = MarketCatalog.load(database)
    runs = json.loads((reports/"forever-nine-dev.json").read_bytes())
    mixed = json.loads((reports/"forever-mixed-dev.json").read_bytes())
    if len(runs)!=9 or {r["spec"] for r in runs}!=set(demos()):
        raise ValueError("Require nine DEV classes")
    if mixed["source"]!="combined" or any(row["source"]!="loot" or row["revision"]!=mixed["revision"] for row in runs):
        raise ValueError("Unexpected sources or different DEV releases")
    snapshot = json.loads((reports/"forever-mixed-buyouts.json").read_bytes())
    if (snapshot["house"],snapshot["region"],snapshot["updated"]) != (mixed["house"],mixed["region"],mixed["marketUpdated"]):
        raise ValueError("Mixed receipt and snapshot are from different markets")
    rows = []
    with Reference(reference/"score") as engine:
        for row in [mixed,*runs]:
            spec = row.get("spec","mage-fire")
            control = import_request(demos()[spec])
            for slot in row["slots"]:
                control["raid"]["parties"][0]["players"][0]["equipment"]["items"][slot] = {}
            player = PlayerGear(control,catalog)
            book = Buyouts(snapshot["auctions"] if row is mixed else [],catalog.resolve)
            add_drops(book,row["locations"],player.faction)
            for goal,field in (("bestDps","native"),("bestValue","nativeValue")):
                if goal=="bestValue" and row is not mixed:
                    continue
                result = replay(engine,catalog,spec,row,goal)
                # Independent preset, same validated slots, sources and purchases.
                winner = row[goal]
                check = compare(native,spec,player,book,winner["changes"],winner=winner,
                                budget=row["budgetCopper"],slots=row["slots"],verify=True)
                if json.loads(json.dumps(check)) != row[field]:
                    raise ValueError(f"{spec} {goal} preset does not reproduce")
                result["presetCheck"] = check
                rows.append(result)
                print(spec,goal,result["gain"],check["gain"],flush=True)
    (reports/"forever-winner-replay.json").write_text(json.dumps(
        dict(engine=WOWSIMS,revision=mixed["revision"],iterations=750,seed=3241701,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","reference","native","reports"):
        parser.add_argument("--"+key,type=Path,required=True)
    verify(**vars(parser.parse_args()))
