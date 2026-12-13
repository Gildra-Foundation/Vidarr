"""Full dungeon rankings for the solo Violet robe and Horned Viking Helmet."""
import argparse
from pathlib import Path

from verify_armor_swaps import control
from verify_dev_uldaman import profile
from verify_rod_pool import capture, measure

CASES = {s:(s,273044,4) for s in ("mage-fire","warlock-destruction","priest-shadow")}
CASES["orc"] = ("warrior-fury",9394,0)


def body(key):
    spec,i,index = CASES[key]
    q = profile("RaceOrc",index) if i==9394 else control(spec,index)
    return dict(profile=q,source="loot",mode="full",slots=[index],
                locations=["uldaman" if i==9394 else "city-of-dalaran"])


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
