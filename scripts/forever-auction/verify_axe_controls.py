"""Reproduce the hand measurements that require a stationary target."""
import argparse
from pathlib import Path
from verify_resource_hands import measure

CASES = {
    "rogue-combat":(11702,),
    "warrior-fury":(11702,274290),
    "hunter-marksmanship":(11702,273046,274430),
    "shaman-elemental":(11702,273046,274430),
}


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","probe","reference","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    args = vars(parser.parse_args())
    args["folder"].mkdir(exist_ok=True)
    for spec,ids in CASES.items():
        slots = {i:((15,"off_hand") if i==274290 else (14,"main_hand")) for i in ids}
        measure(**args,spec=spec,items=slots,melee=spec in ("rogue-combat","warrior-fury"))
