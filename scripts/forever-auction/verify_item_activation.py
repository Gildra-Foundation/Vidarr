"""Cross-check item use in the actual Fury and Combat rotations, including inverted controls."""
import argparse
from copy import deepcopy
import json
import math
import os
from pathlib import Path

from calibrate import digest
from native_loot import NATIVE_SLOTS
from variants import MarketCatalog
from verify_dev_gear import require
from verify_effect_components import sample
from verify_native_drops import controls
from verify_opportunities import score
from verify_utility import primary

FURY = "warrior-fury"
COMBAT = "rogue-combat"
BOOK = 13353
CASES = [(FURY, BOOK), (COMBAT, BOOK), (FURY, 11808), (COMBAT, 11808),
         (FURY, 3456), (FURY, 13382), (FURY, 9492)]


def check_trace(result, active):
    metrics = result["metrics"]
    require(result["actual"] == result["full"] and metrics["complete"] > 0
            and metrics["taken"] == 0 and metrics["harmful"] == 0, "Different measured rotation")
    require((result["full"] != result["stripped"]) == bool(active), "Unexpected effect contribution")
    if active is None:
        require(not metrics["pets"], "Unexpected pet")
        return
    damage, = metrics["pets"]
    require(math.isfinite(damage) and (damage > 0 if active else damage == 0), "Unexpected skeleton DPS")


def alternate(q, spec):
    changed = deepcopy(q)
    actions = changed["raid"]["parties"][0]["players"][0]["rotation"]["priorityList"]
    automatic = [a for a in actions if "autocastOtherCooldowns" in a["action"]]
    require(len(automatic) == int(spec == COMBAT), "Changed cooldown policy")
    if spec == COMBAT:
        actions.remove(automatic[0])
    else:
        actions.insert(0, {"action":{"autocastOtherCooldowns":{}}})
    return changed


def trace(q, index, reference, engine):
    full, metrics = score(reference/"score-opportunities", q)
    actual, _ = score(engine/"score", q)
    clone = deepcopy(q)
    clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][index]["id"] += 82000000
    stripped, _ = score(reference/"score-pair-effect", clone)
    return dict(full=full, stripped=stripped, actual=actual, metrics=metrics)


def run(database, bundle, probe, reference, engine, folder, replay=False):
    os.environ["FOREVER_COUNT_ACTIONS"] = "1"
    catalog = MarketCatalog.load(database)
    profiles = dict(controls(bundle, catalog))
    folder.mkdir(exist_ok=True, parents=True)
    for spec, i in CASES:
        index = 15 if i == BOOK else 13 if i in (3456, 13382) else 0
        q = primary(profiles[spec][3], index, i)
        q["simOptions"]["iterations"] = 750
        base = dict(spec=spec, id=i, index=index, item=digest(catalog.items[i]),
                    slot=NATIVE_SLOTS[index], request=digest(q))
        path = folder/f"{spec}-{i}.json"
        if replay:
            row = json.loads(path.read_bytes())
            require(all(row[k] == v for k,v in base.items()), "Changed fixture")
        else:
            row = base | dict(measured=trace(q, index, reference, engine))
            if i == BOOK:
                row["changed"] = trace(alternate(q, spec), index, reference, engine)
            row["native"] = sample(catalog, profiles, base, bundle, probe, actions=True)
        check_trace(row["measured"], spec == COMBAT if i == BOOK else None)
        if i == BOOK:
            check_trace(row["changed"], spec != COMBAT)
        n = row["native"]
        require(n["observed"] == n["restored"] == n["after"] and n["starts"] == 750
                and all(n[k] == base[k] for k in ("spec","id","item","slot"))
                and n["actions"] and not any("Skeleton" in k for k in n["actions"]),
                "Changed stat-only native projection")
        if not replay:
            path.write_text(json.dumps(row, indent=2)+"\n")
        print(spec, i, row["measured"]["metrics"]["pets"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "bundle", "probe", "reference", "engine", "folder"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--replay", action="store_true")
    run(**vars(parser.parse_args()))
