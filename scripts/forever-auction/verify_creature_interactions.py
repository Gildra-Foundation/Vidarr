"""Measure why conditional gear cannot be approximated by a permanent stat on Orcs."""

import argparse
import json
import math
import os
from copy import deepcopy
from pathlib import Path
from statistics import mean, stdev
from unittest.mock import patch

from inventory import WOWSIMS
from market_jobs import demos, import_request
from native_mobs import TYPES
from reference_calibrate import Reference, perturb
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require
from verify_pair_effects import digest

# These controls deliberately leave all effects enabled on the release worker.
CASES = (
    ("hunter-marksmanship", 11628, 16, 1, {"14": 12, "15": 12}),
    ("warlock-destruction", 2169, 14, 4, {"5": 9}),
)


def compare(bundle, ident, request, restored, neutral):
    direct = "audit-no-fury" if neutral else "score"
    with Reference(bundle / direct) as engine:
        active = engine.score(request)
    with (
        patch.dict(os.environ, WOWSIMS_CONTROL_ITEM=str(ident)),
        Reference(bundle / (direct + "-no-mob")) as engine,
    ):
        removed = engine.score(request)
        added = engine.score(restored)
    scores = {"active": active, "removed": removed, "restored": added}
    require(
        all(len(s) == 750 and min(s) > 0 for s in scores.values())
        and active != removed,
        "Expected a measurable conditional effect",
    )
    gap = [a - b for a, b in zip(added, active, strict=True)]
    return dict(
        neutral=neutral,
        different=sum(v != 0 for v in gap),
        gap=mean(gap),
        error=stdev(gap) / math.sqrt(len(gap)),
        scores={k: digest(v) for k, v in scores.items()},
        dps={k: mean(v) for k, v in scores.items()},
    )


def verify(bundle, database, report):
    require(
        (bundle / "WOWSIMS-REVISION").read_text().strip() == WOWSIMS,
        "Different simulator",
    )
    catalog = MarketCatalog.load(database)
    rows = []
    for spec, ident, index, creature, stats in CASES:
        item = catalog.items[ident]
        require(
            item["mobTypes"] == [creature]
            and item["scalingOptions"]["0"]["mobTypeStats"]
            == [{"mobTypes": [creature], "stats": stats}],
            "Changed item or target",
        )
        for no_pet in ([False, True] if index == 14 else [False]):
            request = import_request(deepcopy(demos()[spec]))
            request["simOptions"] = dict(
                iterations=750, randomSeed="3241701", useLabeledRands=True
            )
            player = request["raid"]["parties"][0]["players"][0]
            require(player["race"] == "RaceOrc", "Unexpected control race")
            if index == 14:
                options = player["warlock"]["options"]["classOptions"]
                require(options["summon"] == "Succubus", "Expected Succubus")
                if no_pet:
                    options["summon"] = "NoSummon"
            gear = player["equipment"]["items"]
            gear[index] = {"id": ident}
            require(sum(r.get("id") == ident for r in gear) == 1, "Duplicate item")
            (target,) = request["encounter"]["targets"]
            target["mobType"] = "MobType" + TYPES[creature]
            restored = request
            for key, value in stats.items():
                restored = perturb(restored, int(key), value)
            for neutral in (False, True):
                result = compare(bundle, ident, request, restored, neutral)
                same = neutral and (index == 16 or no_pet)
                require(
                    result["different"] == (0 if same else 750)
                    and (result["gap"] == 0 if same else result["gap"] > 0)
                    and (result["scores"]["active"] == result["scores"]["restored"])
                    is same,
                    "Unexpected interaction, review the control",
                )
                rows.append(dict(spec=spec, item=ident, noPetOverride=no_pet, **result))
                print(spec, no_pet, neutral, result["different"], result["gap"], flush=True)
    require(rows[2]["gap"] > rows[3]["gap"] > 0, "Missing partial interaction")
    report.write_text(
        json.dumps(
            dict(reference=WOWSIMS, catalog=CATALOG_SHA256, iterations=750, seed=3241701, rows=rows),
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("bundle", "database", "report"):
        parser.add_argument("--" + key, type=Path, required=True)
    verify(**vars(parser.parse_args()))
