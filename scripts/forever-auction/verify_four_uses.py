"""Measure four missing handlers with and without automatic cooldowns. No estimated hits."""
import argparse
import json
from pathlib import Path

from calibrate import digest
from variants import MarketCatalog
from verify_dev_gear import require
from verify_item_activation import FURY, alternate, check_trace, trace
from verify_native_drops import controls
from verify_utility import primary


def run(database, bundle, reference, engine, output):
    catalog = MarketCatalog.load(database)
    player = dict(controls(bundle, catalog))[FURY][3]
    rows = []
    for item, slot in ((3456, 13), (9492, 0), (11808, 0), (13382, 13)):
        request = primary(player, slot, item)
        request["simOptions"]["iterations"] = 750
        for auto, q in ((False, request), (True, alternate(request, FURY))):
            observed = trace(q, slot, reference, engine)
            check_trace(observed, None)
            rows.append(dict(item=item, auto=auto, request=digest(q), **observed))
            print(item, auto, observed["metrics"], flush=True)
    require(len({row["request"] for row in rows}) == 8, "Duplicate rotation")
    output.write_text(json.dumps(dict(profile=FURY, iterations=750, rows=rows), indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "bundle", "reference", "engine", "output"):
        parser.add_argument("--"+key, type=Path, required=True)
    run(**vars(parser.parse_args()))
