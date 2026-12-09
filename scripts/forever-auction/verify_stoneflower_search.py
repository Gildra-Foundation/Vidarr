"""Capture all four Dire Maul pools compatible with the Stoneflower controls."""
import argparse
from pathlib import Path

from verify_armor_swaps import control
from verify_ironweave_search import capture

CASES = {
    "druid": ("druid-balance",14,"dire-maul",8),
    "hunter": ("hunter-marksmanship",14,"dire-maul",12),
    "priest": ("priest-shadow",14,"dire-maul",6),
    "shaman": ("shaman-elemental",14,"dire-maul",9),
}


def body(key):
    spec,index,zone,_ = CASES[key]
    profile = control(spec,index)
    profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][index] = {"id":6220}
    return dict(profile=profile,source="loot",mode="full",slots=[index],locations=[zone])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    capture(parser.parse_args().folder,CASES,body)
