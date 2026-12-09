"""Reconcile tank damage schools against the v22 reader without emitting identities."""
import argparse
from collections import Counter
import csv
import io
import json
from pathlib import Path
import zipfile

from retail_role_log import analyze, CURRENT, DAMAGE, TANKS, number


def school(mask):
    if not 1<=mask<=127:
        raise ValueError("Invalid school mask")
    if mask==1:
        return "physical"
    return "combined" if mask & 1 else "magic"


def incoming(lines,client=CURRENT):
    samples = []

    def records():
        active = False
        for line in lines:
            yield line
            raw = line.rstrip().partition("  ")[2]
            event = raw.partition(",")[0]
            if event=="ENCOUNTER_START":
                tanks = set()
                totals = Counter()
                active = True
            elif event=="ENCOUNTER_END":
                samples.append(dict(totals))
                active = False
            elif active and event=="COMBATANT_INFO":
                row = raw.split(",",26)
                if number(row[25],1) in TANKS:
                    tanks.add(row[1])
            elif active and event in DAMAGE:
                row = next(csv.reader([raw],strict=True))
                if row[5] in tanks:
                    offset = DAMAGE[event]
                    # Damage school comes from the damage suffix, not the
                    # spell's school or the event kind. Some spells are physical.
                    totals[school(number(row[offset+3],1))] += number(row[offset])
                    totals["hits"] += 1

    report = analyze(records(),client)
    output = []
    for fight,totals in zip(report["encounters"],samples,strict=True):
        tanks = [r for r in fight["roles"] if r["spec"] in TANKS]
        hits = sum(r.get("hits",0) for r in tanks)
        amount = sum(r.get(k,0) for r in tanks for k in DAMAGE)
        if not hits or totals.get("hits")!=hits or sum(totals.values())-hits!=amount:
            raise ValueError("Incomplete tank damage evidence")
        output.append(dict(encounter=fight["encounter"],durationMs=fight["durationMs"],
                           specs=sorted(r["spec"] for r in tanks),amount=amount,**totals))
    return dict(client=client,calibration=False,encounters=output)


def read(path,client):
    if path.suffix.lower()!=".zip":
        with path.open(encoding="utf-8-sig") as src:
            return incoming(src,client)
    with zipfile.ZipFile(path) as archive:
        files = archive.infolist()
        if len(files)!=1 or files[0].file_size>300_000_000 or files[0].flag_bits & 1:
            raise ValueError("Expected one bounded log")
        with io.TextIOWrapper(archive.open(files[0]),encoding="utf-8-sig") as src:
            return incoming(src,client)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log",type=Path)
    parser.add_argument("--historical-12-0-5",action="store_true")
    args = parser.parse_args()
    try:
        doc = read(args.log,"12.0.5" if args.historical_12_0_5 else CURRENT)
    except (ValueError,csv.Error,OSError,zipfile.BadZipFile,RuntimeError,EOFError):
        parser.exit(1,"Rejected log. Check build, advanced logging and tank events.\n")
    print(json.dumps(doc,indent=2,sort_keys=True))
