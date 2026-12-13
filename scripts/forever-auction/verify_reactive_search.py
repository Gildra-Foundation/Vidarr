"""Measure the incoming-hit controls in three complete dungeon pools."""
import argparse
from pathlib import Path

from verify_armor_swaps import control
from verify_ironweave_ranking import measure
from verify_ironweave_search import capture

CASES = {
    "belt":("paladin-retribution",7,"alcaz-prison",2),
    "belt-fury":("warrior-fury",7,"alcaz-prison",2),
    "chest":("paladin-retribution",4,"zul-farrak",5),
    "chest-fury":("warrior-fury",4,"zul-farrak",5),
    "gloves":("paladin-retribution",6,"dire-maul",9),
}
ITEMS = {"belt":276742,"belt-fury":276742,"chest":274651,"chest-fury":274651,"gloves":18326}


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
