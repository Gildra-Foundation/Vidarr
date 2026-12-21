"""Check defensive loot with a vacant second ring or trinket."""
import argparse
from pathlib import Path

from verify_armor_swaps import control
from verify_rod_pool import capture,measure
ZONE = {1447:"zul-farrak",280060:"blackmaw-hold"}

CASES = {f"{spec}-{i}":(spec,i,11 if i==1447 else 13) for spec in ("rogue-combat","warrior-fury") for i in (1447,280060)}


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
