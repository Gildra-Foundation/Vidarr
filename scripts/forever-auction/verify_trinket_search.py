"""Check both dungeon sources on non-mana profiles with a vacant second trinket."""
import argparse
from pathlib import Path

from verify_armor_swaps import control
from verify_rod_pool import capture,measure
from verify_trinket_controls import ZONE

CASES = {f"{spec}-{i}":(spec,i,13) for spec in ("rogue-combat","warrior-fury") for i in (18370,11832)}


def body(key):
    spec,i,index = CASES[key]
    return dict(profile=control(spec,index),source="loot",mode="full",slots=[index],locations=[ZONE[i]])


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
