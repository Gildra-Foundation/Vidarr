"""Check both defensive drops against the full Wailing Caverns and Blackfathom Deeps pools."""
import argparse
from pathlib import Path

from verify_armor_swaps import control
from verify_rod_pool import capture, measure

ZONES = {6629:"wailing-caverns",6907:"blackfathom-deeps"}
CASES = {f"{spec}-6629":(spec,6629,3) for spec in ("mage-fire","rogue-combat","warrior-fury")}
CASES["warrior-fury-6907"] = ("warrior-fury",6907,4)


def body(key):
    spec,i,index = CASES[key]
    return dict(profile=control(spec,index),source="loot",mode="full",slots=[index],locations=[ZONES[i]])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--database",type=Path)
    parser.add_argument("--bundle",type=Path)
    parser.add_argument("--revision")
    args = parser.parse_args()
    args.folder.mkdir(exist_ok=True)
    if args.revision:
        capture(args.folder,args.revision,cases=CASES,make_body=body)
    else:
        measure(args.folder,args.database,args.bundle,cases=CASES,make_body=body)
