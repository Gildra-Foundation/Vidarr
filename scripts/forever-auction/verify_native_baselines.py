"""Confirm what ForeverSims actually uses when a preset slot is empty."""

import argparse
import json
from pathlib import Path

from auctions import with_gear
from calibrate import Scorer, digest
from inventory import FOREVERSIMS
from variants import MarketCatalog
from verify_native_drops import controls


def verify(database, bundle, control, report):
    catalog = MarketCatalog.load(database)
    for folder in (bundle, control):
        if (folder / "FOREVERSIMS-REVISION").read_text().strip() != FOREVERSIMS:
            raise ValueError("Wrong ForeverSims revision")
    rows = []
    with Scorer(bundle) as direct, Scorer(control) as inspect:
        for spec, (engine, profile, original, _) in controls(bundle, catalog):
            if spec.endswith("-orc-control"):
                continue
            profile.update(seed=3241701, duration=120, iterations=750)
            for slot in ("full", "main_hand", "off_hand", "ranged"):
                if slot != "full" and not original.get(slot):
                    continue
                gear = original if slot == "full" else original | {slot: 0}
                equipped = with_gear(engine, profile, gear)
                actual = direct.score(engine, equipped)
                observed = inspect.score(engine, equipped)
                state = observed.pop("placement")
                if observed != actual:
                    raise ValueError("Instrumentation changed the simulation")
                if engine == "paladin":
                    if state != gear:
                        raise ValueError("Paladin preset changed")
                    result = {
                        "main_hand": state["main_hand"],
                        "min": actual["stats"]["weapon_min"],
                        "max": actual["stats"]["weapon_max"],
                    }
                else:
                    if state["ids"] != [i for i in gear.values() if i]:
                        raise ValueError("Equipment changed")
                    result = {
                        k: [state[k].get("id"), state[k].get("name")]
                        for k in ("main_hand", "off_hand", "ranged")
                    }
                rows.append(
                    {
                        "spec": spec,
                        "removed": slot,
                        "gear": gear,
                        "effective": result,
                        "direct": digest(actual),
                        "observed": digest(observed),
                    }
                )
            print(spec, len(rows), flush=True)
    data = {
        "revision": FOREVERSIMS,
        "iterations": 750,
        "seconds": 120,
        "seed": 3241701,
        "rows": rows,
    }
    report.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "bundle", "control", "report"):
        parser.add_argument("--" + key, type=Path, required=True)
    verify(**vars(parser.parse_args()))
