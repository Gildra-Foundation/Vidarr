"""Enumerate hunter main-hand loot in four full DEV searches and independently in WoWSims."""
import argparse
from pathlib import Path

from verify_ironweave_ranking import measure
from verify_ironweave_search import capture
from verify_stoneflower_search import body as equipped

CASES = {zone:("hunter-marksmanship",14,zone,n) for zone,n in (
    ("dire-maul",12),("sunken-temple",10),("blackrock-depths",12),("razorfen-downs",5))}
TARGETS = {"dire-maul":18324,"sunken-temple":12463,"blackrock-depths":11816,"razorfen-downs":10758}
PREVIOUS = "cf613b0e1f72da2b97481ac0901a1989014753c8"


class Additional:
    CASES = {
        "zul-farrak":("hunter-marksmanship",14,"zul-farrak",8),
        "blackrock-depths":("shaman-elemental",14,"blackrock-depths",13),
        "stratholme":("hunter-marksmanship",14,"stratholme",12),
        "scholomance":("hunter-marksmanship",14,"scholomance",10),
    }
    TARGETS = {"zul-farrak":9467,"blackrock-depths":11684,"stratholme":13408,"scholomance":14576}
    PREVIOUS = "40fa3fad87541e79b6838d5c24258f8c28222cf6"

    @staticmethod
    def body(key):
        return equipped(Additional.CASES[key][0].split("-")[0]) | dict(locations=[key])


def body(key):
    return equipped("hunter") | dict(locations=[key])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--database",type=Path)
    parser.add_argument("--bundle",type=Path)
    parser.add_argument("--additional",action="store_true")
    args = parser.parse_args()
    cases,request = (Additional.CASES,Additional.body) if args.additional else (CASES,body)
    if args.database and args.bundle:
        measure(args.database,args.bundle,args.folder/"complete.json",cases,request,baseline=6220)
    elif args.database or args.bundle:
        parser.error("Provide both --database and --bundle for offline measurement")
    else:
        capture(args.folder,cases,request)
