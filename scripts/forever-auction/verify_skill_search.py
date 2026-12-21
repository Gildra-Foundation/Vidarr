"""Reproduce seven complete single-slot DEV searches in isolated guest sessions."""
import argparse
import json
from pathlib import Path

from verify_armor_swaps import control
from verify_dev_gear import FIELDS, require, run

CASES = {
    280068: ("rogue-combat", 15, "blackmaw-hold"),
    280026: ("hunter-marksmanship", 6, "shapers-terrace"),
    280016: ("rogue-combat", 4, "shapers-terrace"),
    17754: ("hunter-marksmanship", 8, "maraudon"),
    9414: ("rogue-combat", 8, "uldaman"),
    18505: ("rogue-combat", 7, "dire-maul"),
    22207: ("hunter-marksmanship", 7, "blackrock-depths"),
}


def body(ident):
    spec, slot, zone = CASES[ident]
    return dict(profile=control(spec, slot), source="loot", mode="full", locations=[zone], slots=[slot])


def capture(folder):
    folder.mkdir(exist_ok=True, parents=True)
    for ident in CASES:
        job = run(body(ident))
        require(job["domainExhausted"] and job["visited"]==int(job["domainSize"])==job["scored"]+(ident==280068)
                and job["simulationFights"]==750*job["scored"],"Different search domain")
        data = {k:job[k] for k in FIELDS + ("visited","domainSize") if k in job}
        print(ident,job["domainExhausted"],job.get("visited"),job.get("domainSize"),job["scored"],job["simulationFights"],flush=True)
        (folder/f"{ident}.json").write_text(json.dumps(data,indent=2)+"\n")
        print(ident,job["scored"],[x["item"] for x in (job.get("bestDps") or {}).get("changes",[])],
              (job.get("bestDps") or {}).get("gain"),(job.get("native") or {}).get("gain"),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    capture(parser.parse_args().folder)
