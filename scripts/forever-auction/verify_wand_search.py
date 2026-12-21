"""Measure all three Uldaman wand upgrades against an empty ranged slot."""
import argparse
from pathlib import Path

from verify_armor_swaps import control
from verify_ironweave_ranking import measure
from verify_ironweave_search import capture

CASES = {s:(s,16,"uldaman",2) for s in ("mage-fire","priest-shadow","warlock-destruction")}


def body(spec):
    return dict(profile=control(spec,16),source="loot",mode="full",slots=[16],locations=["uldaman"])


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
