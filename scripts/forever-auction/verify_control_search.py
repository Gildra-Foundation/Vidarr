"""Full dungeon pools for fear resistance, movement, stuns and slowing effects."""
import argparse
from pathlib import Path

from verify_armor_swaps import control
from verify_rod_pool import capture, measure

ZONES = {273820:"the-stockade",273643:"shadowfang-keep",274152:"razorfen-kraul",274641:"zul-farrak"}
CASES = {f"{spec}-{i}":(spec,i,11 if i==273820 else 13)
         for spec in ("rogue-combat","mage-fire") for i in ZONES}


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
