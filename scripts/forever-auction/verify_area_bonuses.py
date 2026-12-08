"""Measure defensive set bonuses independently of DPS on the DEV control profiles."""
import argparse
import json
import math
from pathlib import Path
import subprocess

from calibrate import COVERAGE
from inventory import WOWSIMS
from market_jobs import import_request
from player_gear import PlayerGear
from reference_calibrate import perturb
from variants import MarketCatalog
from verify_area_search import CASES
from verify_armor_swaps import control
from verify_bonus_armor import read_stats
from verify_dev_gear import require

BONUSES = {
    2133: ("StatShadowResistance", 5),
    2135: ("StatArmor", 100),
    2136: ("StatFireResistance", 10),
}


def verify(database, bundle, report):
    require((bundle/"WOWSIMS-REVISION").read_text().strip() == WOWSIMS, "Wrong engine")
    catalog = MarketCatalog.load(database)
    rows = []
    with subprocess.Popen([bundle/"stats"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
        try:
            for spec, slot, _, item, companion in CASES:
                if not companion:
                    continue
                other_slot, other_item = companion
                set_id = catalog.items[item]["setId"]
                require(set_id == catalog.items[other_item]["setId"], "Wrong set companion")
                stat, amount = BONUSES[set_id]
                index = COVERAGE["marketStatIndices"][stat]
                profile = import_request(control(spec, slot))
                gear = profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
                values = []
                for first, second in ((False, False), (False, True), (True, False), (True, True)):
                    gear[slot] = {"id": item} if first else {}
                    gear[other_slot] = {"id": other_item} if second else {}
                    player = PlayerGear(profile, catalog)
                    require(player.valid(player.original), "Illegal defensive control")
                    values.append(read_stats(proc, profile)[index])
                neither, other, single, both = values
                difference = both - single - other + neither
                subtracted = read_stats(proc, perturb(profile, index, -amount))[index]
                require(all(math.isclose(x, amount, rel_tol=0, abs_tol=1e-8)
                            for x in (difference, both - subtracted)), "Two-piece effect differs")
                rows.append(dict(spec=spec, setId=set_id, item=item, companion=other_item,
                                 stat=stat, neither=neither, other=other, single=single, both=both,
                                 isolated=difference, afterSubtraction=subtracted))
        finally:
            proc.stdin.close()
    require(proc.returncode == 0 and {r["setId"] for r in rows} == BONUSES.keys(), "Missing bonus")
    report.write_text(json.dumps(dict(engine=WOWSIMS, rows=rows), indent=2) + "\n")
    print("PASS three two-piece bonuses, four loadouts plus independent subtraction per set")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "bundle", "report"):
        parser.add_argument("--"+key, type=Path, required=True)
    verify(**vars(parser.parse_args()))
