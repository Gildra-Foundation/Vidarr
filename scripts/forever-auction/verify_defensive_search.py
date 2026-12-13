"""Reconcile four complete defensive item pools, including alternatives with zero gain."""
import argparse
from pathlib import Path

from verify_armor_swaps import control
from verify_ironweave_ranking import measure
from verify_ironweave_search import capture

CASES = {
    "ring": ("warrior-fury",10,"blackrock-depths",5),
    "trinket": ("paladin-retribution",12,"blackrock-depths",5),
    "shoulders": ("warrior-fury",2,"scholomance",8),
    "wrist": ("warrior-fury",5,"dire-maul",8),
}
ITEMS = dict(ring=11669,trinket=11810,shoulders=13955,wrist=18351)


def body(key):
    spec,slot,zone,_ = CASES[key]
    return dict(profile=control(spec,slot),source="loot",mode="full",slots=[slot],locations=[zone])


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
        for key,case in CASES.items():
            capture(args.folder,{key:case},body,excluded=int(case[1] in (10,12)))
