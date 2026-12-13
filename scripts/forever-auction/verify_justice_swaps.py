"""Measure both trinket slots, including the two verified passive starting items."""
import argparse
import json
import math
from pathlib import Path
from statistics import mean

from auctions import with_gear
from calibrate import Scorer, digest
from native_justice import ITEM, ITEM_HASH, PATCH, REVISIONS, validate
from native_loot import catalog_data, passive_row
from native_utility import ENCOUNTER
from variants import MarketCatalog
from verify_native_drops import controls


def verify(args):
    catalog = MarketCatalog.load(args.database)
    records, results = [], []
    for spec, (engine, profile, gear, player) in controls(args.bundle, catalog):
        if spec not in ("paladin-retribution", "rogue-combat", "warrior-fury"):
            continue
        validate(args.bundle, catalog.items[ITEM], player.request["encounter"])
        if (gear["trinket1"] != ITEM or gear["trinket2"] != 13965
                or digest(player.request["encounter"]) != ENCOUNTER):
            raise ValueError("Unexpected preset")
        profile.update(iterations=750, seed=3241701, duration=120)
        rows = {i: passive_row(catalog, i, engine, [i]) for i in (273298, 274615)}
        with (catalog_data(args.bundle, engine, set(rows), list(rows.values())) as data,
              Scorer(args.bundle, data) as current, Scorer(args.probe, data) as probe):
            for slot, other in (("trinket1", "trinket2"), ("trinket2", "trinket1")):
                equipped = gear | {slot: ITEM, other: 13965}
                trial = with_gear(engine, profile, equipped)
                after = current.score(engine, trial)
                check = probe.score(engine, trial)
                rolls, hits, blocked = check.pop("justice")
                if (check != after or rolls < 10000 or not 0 < hits < rolls
                        or abs(hits - .01 * rolls) > 5 * math.sqrt(rolls * .0099)):
                    raise ValueError("Unexpected proc model")
                for old in (0, *rows):
                    previous = rows[old]["id"] if old else 0
                    control = with_gear(engine, profile, equipped | {slot: previous})
                    before = current.score(engine, control)
                    clean = probe.score(engine, control)
                    key = "attack_power" if engine == "paladin" else "attackPower"
                    if (clean.pop("justice") != [0, 0, 0] or clean != before
                            or not math.isclose(after["stats"][key] - before["stats"][key], 12, abs_tol=1e-8)):
                        raise ValueError("Incorrect item removal")
                    entry = [spec, slot, old, digest(catalog.items[old]) if old else None, digest(control),
                             digest(trial), digest(before), digest(after)]
                    records.append(entry)
                    results.append(dict(spec=spec, slot=slot, old=old, rolls=rolls, hits=hits,
                                        blocked=blocked, before=mean(before["scores"]), after=mean(after["scores"])))
                print(spec, slot, rolls, hits, blocked, flush=True)
    if len(records) != 18:
        raise ValueError("Missing placements")
    revisions = REVISIONS | dict(patch=PATCH, item=ITEM_HASH, encounter=ENCOUNTER)
    args.table.write_text(json.dumps(dict(revisions=revisions, rows=records), separators=(",", ":")) + "\n")
    args.report.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("database", "bundle", "probe", "report", "table"):
        parser.add_argument("--" + key, type=Path, required=True)
    verify(parser.parse_args())
