"""Measure four complete dungeon pools including a stationary-only candidate."""
import argparse
from pathlib import Path

from verify_armor_swaps import control
from verify_ironweave_ranking import measure
from verify_ironweave_search import capture

CASES = {
    "smelting":("hunter-marksmanship",8,"the-deadmines",3),
    "revival":("mage-fire",0,"scarlet-monastery",3),
    "threat":("shaman-elemental",0,"dire-maul",4),
    "movement":("rogue-combat",3,"wailing-caverns",4),
}
ITEMS = {"smelting":5199,"revival":7720,"threat":18308,"movement":273084}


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
        capture(args.folder,CASES,body)
