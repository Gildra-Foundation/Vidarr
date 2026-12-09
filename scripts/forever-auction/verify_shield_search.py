"""Verify the warrior shield pools for the Deadmines and Horde Uldaman."""
import argparse
from pathlib import Path

from verify_rod_pool import capture, measure

from verify_dev_uldaman import profile

CASES = {"buckler":("warrior-fury",5443,15),"olaf":("warrior-fury",9404,15)}


def body(key):
    spec,i,index = CASES[key]
    return dict(profile=profile("RaceOrc" if i==9404 else "RaceHuman",index),source="loot",mode="full",
                slots=[index],locations=["uldaman" if i==9404 else "the-deadmines"])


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
