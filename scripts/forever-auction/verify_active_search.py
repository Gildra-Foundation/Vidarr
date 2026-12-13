"""Rank every ring or trinket in the selected dungeon with a vacant second slot."""
import argparse
from pathlib import Path

from verify_active_defenses import SPECS
from verify_armor_swaps import control
from verify_rod_pool import capture, measure

CASES = {f"{spec}-{i}":(spec,i,11 if i==13143 else 13)
         for spec in SPECS for i in (13143,13164,280074)}


def body(key):
    spec,i,index = CASES[key]
    zone = "blackmaw-hold" if i==280074 else "blackrock-spire"
    return dict(profile=control(spec,index),source="loot",mode="full",slots=[index],locations=[zone])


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
