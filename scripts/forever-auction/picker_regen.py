"""Generate the Forever DPS caveat list from the pinned WoWSims catalog."""
import json
from pathlib import Path
import sys

from inventory import WOWSIMS
from variants import CATALOG_SHA256, MarketCatalog


def export(database):
    catalog = MarketCatalog.load(database)
    hp5 = {}
    for ident, item in sorted(catalog.items.items()):
        options = item.get("scalingOptions", {})
        if not any(row.get("hp5") for row in options.values()):
            continue
        value = options.get("0", {}).get("hp5")
        if set(options) != {"0"} or type(value) is not int or value <= 0:
            raise ValueError(f"Review conditional health regeneration on {ident}")
        hp5[ident] = value
    if len(hp5) != 70:
        raise ValueError("Unexpected HP5 domain")
    return json.dumps(dict(engine=WOWSIMS, catalog=CATALOG_SHA256, hp5=hp5), separators=(",", ":"))


if __name__ == "__main__":
    print(export(Path(sys.argv[1])))
