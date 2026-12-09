"""Measure off-hand dungeon pools without duplicating a locked main hand."""
import argparse
from pathlib import Path

from verify_armor_swaps import control
from verify_ironweave_ranking import measure
from verify_ironweave_search import capture

CASES = {
    "scarlet-monastery":("warrior-fury",15,"scarlet-monastery",6),
    "stratholme":("warrior-fury",15,"stratholme",11),
    "the-drowned-city":("warrior-fury",15,"the-drowned-city",3),
    "maraudon":("hunter-marksmanship",15,"maraudon",3),
}
TARGETS = {"scarlet-monastery":7726,"stratholme":13375,"the-drowned-city":274608,"maraudon":17738}


def body(key):
    spec,slot,zone,_ = CASES[key]
    q = control(spec,slot)
    if key=="maraudon":
        q["raid"]["parties"][0]["players"][0]["equipment"]["items"][14] = {"id":6220}
    return dict(profile=q,source="loot",mode="full",slots=[slot],locations=[zone])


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
