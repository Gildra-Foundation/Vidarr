"""Rank all dungeon alternatives for the seven measured damage effects."""
import argparse
from pathlib import Path

from verify_armor_swaps import control
from verify_rod_pool import capture, measure

CASES = {str(i): (spec,i,index) for spec,i,index in [('druid-balance', 13937, 14), ('mage-fire', 280032, 13), ('hunter-marksmanship', 274609, 0), ('hunter-marksmanship', 280071, 13), ('druid-balance', 11750, 14), ('mage-fire', 17780, 14), ('mage-fire', 22268, 13)]}
ZONES = {13937: 'scholomance', 280032: 'shapers-terrace', 274609: 'the-drowned-city', 280071: 'blackmaw-hold', 11750: 'blackrock-depths', 17780: 'maraudon', 22268: 'blackrock-spire'}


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
