"""Measure complete dungeon pools for the nine final Forever item controls."""
import argparse
from pathlib import Path

from verify_armor_swaps import control
from verify_rod_pool import capture, measure

POOLS = {
    273840: ("mage-fire", 13, "blackfathom-deeps"),
    13353: ("warrior-fury", 15, "stratholme"),
    13382: ("warrior-fury", 13, "stratholme"),
    3456: ("warrior-fury", 13, "scarlet-monastery"),
    5198: ("mage-fire", 16, "the-deadmines"),
    9492: ("warrior-fury", 0, "gnomeregan"),
    11808: ("warrior-fury", 0, "blackrock-depths"),
    18354: ("warlock-destruction", 13, "dire-maul"),
    276743: ("mage-fire", 13, "alcaz-prison"),
}
CASES = {str(i):(spec,i,index) for i,(spec,index,_) in POOLS.items()}


def body(key):
    spec, index, zone = POOLS[int(key)]
    return dict(profile=control(spec,index), source="loot", mode="full", slots=[index], locations=[zone])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--revision")
    args = parser.parse_args()
    args.folder.mkdir(exist_ok=True)
    if args.revision:
        capture(args.folder, args.revision, cases=CASES, make_body=body)
    else:
        measure(args.folder, args.database, args.bundle, cases=CASES, make_body=body)
