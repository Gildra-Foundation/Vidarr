"""Measure HP5 drops on fixed DPS profiles. Never infer combat regen or survival."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess

from auctions import EquipLimits, with_gear
from calibrate import Scorer, SLOTS, digest
from inventory import FOREVERSIMS, WOWSIMS
from loot_sources import locations
from market_jobs import import_request
from native_hands import translate
from native_loot import NATIVE_SLOTS, catalog_data, engine_id, passive_row, validate_set_change
from player_gear import PlayerGear
from reference_calibrate import Reference
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data
from verify_native_hands import check_state


def candidates(catalog):
    result = {}
    for zone in locations().values():
        for drop in zone["drops"]:
            item = catalog.items[drop["id"]]
            value = item["scalingOptions"]["0"].get("hp5")
            if value:
                require(type(value) is int and value > 0, "Invalid HP5")
                result[item["id"]] = value
    require(len(result) == 20, "Changed HP5 domain")
    return dict(sorted(result.items()))


def primary(process, direct, catalog, player, index, ident):
    q = import_request(deepcopy(player.request))
    q["simOptions"] = dict(iterations=32, randomSeed="3241701", useLabeledRands=True)
    pack = q["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    pack[index] = {"id": ident}
    equipped = PlayerGear(q, catalog)
    require(equipped.valid(equipped.original), "Illegal primary placement")
    process.stdin.write(json.dumps(q) + "\n")
    process.stdin.flush()
    observed = json.loads(process.stdout.readline())
    scores = direct.score(q)
    require(observed["starts"] == 32 and observed["scores"] == scores and min(scores) > 0,
            "Reference health probe changed the scores")
    return dict(starts=observed["starts"], losses=observed["losses"], scores=digest(scores))


def group(catalog, spec, engine, player, original, ids, skipped):
    for ident in ids:
        item = deepcopy(catalog.items[ident])
        item["scalingOptions"]["0"].pop("hp5")
        plain = MarketCatalog([item], [])
        for index in player.eligible_slots(item):
            slot = NATIVE_SLOTS[index]
            try:
                require(ident not in original.values() and EquipLimits(catalog.items).valid(original | {slot: ident}),
                        "Incompatible native control")
                trial = validate_set_change(catalog, original, {slot: ident})
                if index >= 14:
                    row = translate(plain, ident, engine, engine_id(engine, ident))
                else:
                    row = passive_row(plain, ident, engine, [ident], spec=spec, slot=slot)
                require(slot in row["equipSlots"] and trial[slot] == ident, "Slot mismatch")
            except ValueError as exc:
                skipped.append([spec, ident, slot, str(exc)])
            else:
                yield ident, index, slot, row


def verify(database, bundle, control, reference, report, specs):
    for folder in (bundle, control):
        require((folder/"FOREVERSIMS-REVISION").read_text().strip() == FOREVERSIMS, "Wrong native revision")
    require((reference/"WOWSIMS-REVISION").read_text().strip() == WOWSIMS, "Wrong primary revision")
    catalog = MarketCatalog.load(database)
    ids = candidates(catalog)
    rows, skipped = [], []
    with Reference(reference/"score") as direct, subprocess.Popen(
            [reference/"score-health"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process:
        try:
            for spec, (engine, profile, original, player) in controls(bundle, catalog):
                if spec.endswith("-orc-control") or (specs and spec not in specs):
                    continue
                require(not any(catalog.items[i]["scalingOptions"]["0"].get("hp5")
                                for i in original.values() if i), "HP5 on original native gear")
                profile.update(iterations=750, duration=120, seed=3241701)
                placements = list(group(catalog, spec, engine, player, original, ids, skipped))
                records = {i: row for i, _, _, row in placements}
                print(spec, len(placements), flush=True)
                with (catalog_data(bundle, engine, set(records), list(records.values())) as data,
                      neutral_data(data, {r["id"] for r in records.values()}) as blank,
                      Scorer(control, data) as diagnostic, Scorer(bundle, blank) as probe):
                    for ident, index, slot, item in placements:
                        try:
                            ref = primary(process, direct, catalog, player, index, ident)
                            gear = original | {slot: item["id"]}
                            trial = with_gear(engine, profile, gear)
                            observation = diagnostic.score(engine, trial)
                            starts, losses = observation.pop("starts"), observation.pop("losses")
                            require(starts == 750, "Missing health tracking")
                            key = slot if engine == "paladin" else SLOTS[slot]
                            replay = probe.score(engine, trial, dict(slot=key, changes=item["stats"]))
                            if index >= 14:
                                check_state(engine, gear, slot, item, catalog.items[ident], replay, observation)
                            else:
                                state = observation.pop("placement")
                                require(state == gear if engine == "paladin" else
                                        state["ids"] == [x for x in gear.values() if x], "Gear changed")
                            require(replay == observation and min(replay["scores"]) > 0,
                                    "Native probe differs from item")
                        except ValueError as exc:
                            skipped.append([spec, ident, slot, str(exc)])
                            print("REJECT", skipped[-1], flush=True)
                            continue
                        rows.append(dict(spec=spec, id=ident, slot=slot, hp5=ids[ident], reference=ref,
                                         item=digest(catalog.items[ident]), row=digest(item), trial=digest(trial),
                                         starts=starts, losses=losses, direct=digest(observation), probe=digest(replay)))
                        print(ident, slot, ref["losses"], losses, flush=True)
        finally:
            process.stdin.close()
    require(process.returncode == 0, "Health worker failed")
    report.write_text(json.dumps(dict(catalog=CATALOG_SHA256, native=FOREVERSIMS, reference=WOWSIMS,
                                      rows=rows, skipped=skipped), indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "bundle", "control", "reference", "report"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--specs", nargs="*")
    verify(**vars(parser.parse_args()))
