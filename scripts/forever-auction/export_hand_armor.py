"""Publish only the individually reviewed and independently repeated placements."""

import argparse
import json
import math
from pathlib import Path

from calibrate import digest
from inventory import FOREVERSIMS, WOWSIMS
from native_armor import BONUS
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require

REVIEWED = "34ed3b2161c7f764c696bf88a8c3a46a14b03a2e3c8733293e2eda9c00080fe4"


def export(first, second, database, output):
    report = json.loads(first.read_bytes())
    require(
        first.read_bytes() == second.read_bytes() and not first.samefile(second),
        "Independent reports differ or are missing",
    )
    require(
        digest(report) == REVIEWED
        and report["native"] == FOREVERSIMS
        and report["reference"] == WOWSIMS
        and report["catalog"] == CATALOG_SHA256,
        "Unreviewed measurement",
    )
    catalog = MarketCatalog.load(database)
    placements = []
    items = {}
    for row in report["rows"]:
        if "refused" in row:
            require(
                "direct" not in row and row["bonus"] == 0 and row["ordinary"] > 0,
                "Recheck exclusion",
            )
            continue
        ident = row["id"]
        item = catalog.items[ident]
        require(
            row["amount"] == item["scalingOptions"]["0"]["stats"][str(BONUS)] > 0
            and row["bonus"] > 0
            and all(
                math.isclose(row[k], row["bonus"], rel_tol=0, abs_tol=1e-8)
                for k in ("nativeDelta", "ordinary", "field")
            )
            and row["direct"] == row["probe"] == row["diagnostic"] != row["without"]
            and row["minusBonusScores"] == row["minusOrdinaryScores"],
            "Different engine evidence",
        )
        items[str(ident)] = digest(item)
        placements.append([row["spec"], ident, row["slot"], row["row"]])
    require(
        len({tuple(p[:3]) for p in placements}) == len(placements) == 17
        and len(items) == 6,
        "Unexpected domain",
    )
    table = {
        "native": FOREVERSIMS,
        "reference": WOWSIMS,
        "catalog": CATALOG_SHA256,
        "proof": REVIEWED,
        "items": items,
        "placements": sorted(placements),
    }
    output.write_text(json.dumps(table, indent=2, sort_keys=True) + "\n")
    print(digest(table))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("first", "second", "database", "output"):
        parser.add_argument(name, type=Path)
    export(**vars(parser.parse_args()))
