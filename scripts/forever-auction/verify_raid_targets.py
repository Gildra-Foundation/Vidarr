"""Paired raid checks with identical seeds, gear, target and rotation per pair."""
import sys
from pathlib import Path
from statistics import mean

from auctions import Buyouts
from loot_sources import add_drops, locations
from raid_engine import check_bundle, combat_catalog
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_drop_equipment import candidates, profiles


def verify(bundle, database):
    check_bundle(bundle)
    catalog = combat_catalog(bundle, MarketCatalog.load(database))
    people = dict(profiles(catalog))
    book = Buyouts([])
    add_drops(book, [k for k, zone in locations().items() if zone["kind"] == "raid"])
    with Reference(bundle/"score") as engine, Reference(bundle/"stripped") as control:
        for ident, spec, target in [(278614, "warrior-fury", "Giant"),
                                    (278659, "mage-fire", "Beast"),
                                    (278668, "druid-balance", "Beast")]:
            p = people[spec]
            gear = next(g for i, _, g, _ in candidates(p, book) if i == ident)
            p.request["simOptions"]["iterations"] = 128
            for mob in ["Humanoid", target]:
                p.request["encounter"]["targets"][0]["mobType"] = "MobType" + mob
                actual = p.fight(engine, gear)
                other = control.score(p.request)
                print(ident, spec, mob, mean(actual) - mean(other), flush=True)
                if (mob == target and mean(actual) <= mean(other)) or (mob != target and actual != other):
                    raise ValueError(f"Unexpected conditional bonus for {ident} on {mob}")


if __name__ == "__main__":
    verify(*map(Path, sys.argv[1:]))
