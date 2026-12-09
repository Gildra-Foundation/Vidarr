"""Measure both engines on all four Blackrock Depths trinkets and an empty slot."""
import argparse
from pathlib import Path

from verify_armor_swaps import control
from verify_ironweave_ranking import measure
from verify_ironweave_search import capture

from native_second_wind import ITEM, SPECS

CASES = {spec: (spec, 13, "blackrock-depths", 5) for spec in SPECS}
ITEMS = dict.fromkeys(CASES, ITEM)


def body(key):
    spec,index,zone,_ = CASES[key]
    return dict(profile=control(spec,index),source="loot",mode="full",slots=[index],locations=[zone])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--database",type=Path)
    parser.add_argument("--bundle",type=Path)
    args = parser.parse_args()
    if args.database and args.bundle:
        measure(args.database,args.bundle,args.folder/"complete.json",CASES,body)
    elif args.database or args.bundle:
        parser.error("Provide both --database and --bundle for offline measurement")
    else:
        capture(args.folder,CASES,body,excluded=1)
