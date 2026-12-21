"""Recheck the loss-free and unused ranged slot assumptions with the corrected proc."""
import argparse
import json
from pathlib import Path

from calibrate import Scorer, digest
from native_justice import ITEM
from native_loot import catalog_data
from variants import MarketCatalog
from verify_justice import trials
from verify_native_drops import controls


def verify(args):
    catalog = MarketCatalog.load(args.database)
    field = "losses" if args.kind == "regen" else "attempts"
    results = []
    for spec, (engine, profile, gear, _) in controls(args.bundle, catalog):
        if ITEM not in gear.values():
            continue
        profile.update(iterations=750, seed=3241701, duration=120)
        tasks = [t for t in trials(spec, engine, profile, gear, catalog) if t[0] == args.kind]
        if not tasks:
            continue
        records = {t[1]: t[4] for t in tasks}
        with (catalog_data(args.bundle, engine, set(records), list(records.values())) as data,
              Scorer(args.probe, data) as scorer):
            for _, ident, slot, trial, row, _ in tasks:
                check = scorer.score(engine, trial)
                placement = check.pop("placement")
                starts, events = check.pop("starts"), check.pop(field)
                equipped = gear | {slot: row["id"]}
                actual = placement if engine == "paladin" else placement["ids"]
                expected = equipped if engine == "paladin" else [i for i in equipped.values() if i]
                if (actual != expected or starts != 750 or events != 0 or min(check["scores"]) <= 0):
                    raise ValueError((spec, ident, slot, starts, events))
                results.append([spec, ident, slot, digest(trial), digest(check), starts, events])
        print(spec, len(tasks), field, 0, flush=True)
    args.report.write_text(json.dumps({field: results}, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=("regen", "passive-ranged"))
    for key in ("database", "bundle", "probe", "report"):
        parser.add_argument("--" + key, type=Path, required=True)
    verify(parser.parse_args())
