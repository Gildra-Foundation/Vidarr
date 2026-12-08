"""Export reviewed conditional controls only after checking all source measurements."""

import argparse
import json
from pathlib import Path

from calibrate import digest
from variants import MarketCatalog
from verify_creature_slots import require, review


def export(database, bundle, reports, output):
    review(database, bundle, reports)
    data = json.loads((reports / "conditional-slots.json").read_bytes())
    catalog = MarketCatalog.load(database)
    require(
        len(data["accepted"]) == 155
        and len(data["refused"]) == 15
        and len(data["excluded"]) == 14,
        "Review changed domain",
    )
    table = {k: data[k] for k in ("catalog", "reference", "native")}
    table["items"] = {
        str(i): digest(catalog.items[i])
        for i in sorted({r[1] for r in data["accepted"]})
    }
    table["placements"] = data["accepted"]
    require(len(table["items"]) == 17, "Incomplete item coverage")
    output.write_text(json.dumps(table, indent=2) + "\n")
    print(digest(table))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database", "bundle", "reports", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    export(**vars(parser.parse_args()))
