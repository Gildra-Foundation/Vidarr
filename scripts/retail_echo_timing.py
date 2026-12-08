"""Measure Holy priest Echo of Light timing without exporting a single player's log."""
import argparse
from collections import Counter
import csv
from datetime import datetime
import io
import json
from pathlib import Path
from statistics import median
import zipfile

from retail_role_log import analyze, CURRENT, number

APPLY = "SPELL_AURA_APPLIED"
REFRESH = "SPELL_AURA_REFRESH"
REMOVE = "SPELL_AURA_REMOVED"
TICK = "SPELL_PERIODIC_HEAL"


def summary(intervals):
    if not intervals:
        return {"count":0}
    return dict(count=len(intervals),minimumMs=min(intervals)/1000,
                medianMs=median(intervals)/1000,maximumMs=max(intervals)/1000)


def timing(lines,client=CURRENT):
    spans, initial, refreshed, ordinary, unrefreshed = [], [], [], [], []
    counts, tails, singles = Counter(), Counter(), Counter()

    def observe():
        active = False
        for line in lines:
            yield line  # The v22 reader validates version, roster, healing and fight boundaries first.
            stamp, _, record = line.rstrip().partition("  ")
            event = record.partition(",")[0]
            if event=="ENCOUNTER_START":
                active = True
                roster, streams = {}, {}
            elif event=="ENCOUNTER_END":
                counts["unfinished"] += len(streams)
                active = False
            elif active and event=="COMBATANT_INFO":
                values = record.split(",",26)
                roster[values[1]] = number(values[25],1)
            elif active and event in (APPLY,REFRESH,REMOVE,TICK) and ",77489," in record:
                values = next(csv.reader([record],strict=True))
                if len(values)<10 or values[9]!="77489" or roster.get(values[1])!=257:
                    continue
                if len(values)!=(36 if event==TICK else 13) or not values[5]:
                    raise ValueError("Invalid Echo event")
                dt = datetime.strptime(stamp,"%m/%d/%Y %H:%M:%S.%f")
                now = ((dt.toordinal()*24+dt.hour)*3600+dt.minute*60+dt.second)*1_000_000+dt.microsecond
                key = values[1],values[5]
                if event==TICK:
                    counts["ticks"] += 1
                    counts["effectiveHealing"] += number(values[31])-number(values[33])
                if event==APPLY:
                    if key in streams:
                        counts["unfinished"] += 1
                    streams[key] = (now,[],[])
                    continue
                if key not in streams:
                    counts["orphanEvents"] += 1
                    continue
                start, updates, ticks = streams[key]
                if now<max(start,updates[-1] if updates else start,ticks[-1] if ticks else start):
                    raise ValueError("Reversed Echo timestamps")
                if event==TICK:
                    ticks.append(now)
                elif event==REFRESH:
                    updates.append(now)
                elif event==REMOVE:
                    del streams[key]
                    if not updates:
                        singles[len(ticks)] += 1
                        if len(ticks)==2:
                            spans.append(now-start)
                            initial.append(ticks[0]-start)
                            unrefreshed.append(ticks[1]-ticks[0])
                    else:
                        tails[sum(t>updates[-1] for t in ticks)] += 1
                        for left,right in zip(ticks,ticks[1:]):
                            # Ties are ambiguous in the log. Count them separately.
                            if left in updates or right in updates:
                                counts["tiedIntervals"] += 1
                            elif any(left<t<right for t in updates):
                                refreshed.append(right-left)
                            else:
                                ordinary.append(right-left)

    result = analyze(observe(),client)
    amount = sum(role.get("bySpell:77489",0) for fight in result["encounters"]
                 for role in fight["roles"] if role["spec"]==257)
    if amount!=counts["effectiveHealing"] or not counts["ticks"]:
        raise ValueError("No matching Holy priest events")
    return dict(client=client,calibration=False,encounters=len(result["encounters"]),spell=77489,
                counts=dict(counts),withoutRefresh=dict(singles),afterLastRefresh=dict(tails),
                duration=summary(spans),firstTick=summary(initial),secondTickInterval=summary(unrefreshed),
                intervalWithRefresh=summary(refreshed),intervalWithoutRefresh=summary(ordinary))


def read(path,client):
    if path.suffix.lower()!=".zip":
        with path.open(encoding="utf-8-sig") as src:
            return timing(src,client)
    with zipfile.ZipFile(path) as archive:
        files = archive.infolist()
        if len(files)!=1 or files[0].file_size>300_000_000 or files[0].flag_bits & 1:
            raise ValueError("Expected one bounded log")
        with io.TextIOWrapper(archive.open(files[0]),encoding="utf-8-sig") as src:
            return timing(src,client)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log",type=Path)
    parser.add_argument("--historical-12-0-5",action="store_true")
    args = parser.parse_args()
    try:
        doc = read(args.log,"12.0.5" if args.historical_12_0_5 else CURRENT)
    except (ValueError,csv.Error,OSError,zipfile.BadZipFile,RuntimeError,EOFError):
        parser.exit(1,"Rejected log. Check build, advanced logging and Echo of Light events.\n")
    print(json.dumps(doc,indent=2,sort_keys=True))
