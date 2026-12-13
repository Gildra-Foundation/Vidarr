"""Reconcile the effect screens with each legal placement, source and registry entry."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import math

from auctions import EquipLimits, with_gear
from calibrate import digest
from inventory import FOREVERSIMS, WOWSIMS
from native_justice import PATCH
from native_loot import NATIVE_SLOTS
from picker_effects import OUTPUT
from variants import CATALOG_SHA256, MarketCatalog
from recheck_remaining_effects import select
from verify_dev_gear import require
from verify_native_drops import controls
from verify_remaining_effects import pool, placements


def read(path):
    with path.open() as stream:
        return json.loads(next(stream)),[json.loads(line) for line in stream]


def samples(row,count):
    require(type(row["identicalFights"]) is int and 0<=row["identicalFights"]<=count and
            math.isfinite(row["dpsPerUnit"]) and math.isfinite(row["standardError"]) and row["standardError"]>=0,
            "Invalid paired samples")
    equal = row["full"]==row["stripped"]
    require(equal==(row["identicalFights"]==count) and
            (not equal or row["dpsPerUnit"]==row["standardError"]==0),"Wrong comparison")
    return not equal


def audit(database,bundle,folder,iterations):
    catalog = MarketCatalog.load(database)
    sources = pool(folder/"remaining.csv",catalog)
    require((bundle/"FOREVERSIMS-REVISION").read_text().strip()==FOREVERSIMS and
            (bundle/"JUSTICE-REVISION").read_text().strip()==PATCH,"Wrong native database")
    left,right = {},{}
    primary = defaultdict(list)
    native = defaultdict(list)
    exclusions = Counter()
    headers = json.loads(OUTPUT.read_bytes())
    require(headers["engine"]==WOWSIMS and headers["catalog"]==CATALOG_SHA256,"Stale registry")
    unverified = set(headers["unverified"])
    streams = []
    for part in (0,1):
        header,rows = read(folder/f"part{part}.jsonl")
        require(header==dict(catalog=CATALOG_SHA256,reference=WOWSIMS,iterations=iterations,part=part,
                sources={str(i):v for i,v in sources.items()}),"Incorrect primary domain")
        streams.append(iter(rows))
    for index,(info,q) in enumerate(placements(catalog,sources)):
        row = next(streams[index%2],None)
        require(row and all(row[k]==v for k,v in info.items()),"Missing or reordered comparison")
        if q is None:
            require(row==info | dict(excluded="invalid loadout"),"Invalid gear accepted")
            exclusions["primary"] += 1
            continue
        q["simOptions"] = dict(iterations=iterations,randomSeed="3241701",useLabeledRands=True)
        require(row["request"]==digest(q) and row["original"]==row["full"],"Changed primary profile")
        primary[row["id"]].append(samples(row,iterations))
        left[row["spec"],row["id"],NATIVE_SLOTS[row["slot"]]] = row
    require(all(next(stream,None) is None for stream in streams) and primary.keys()==sources.keys(),"Incomplete screen")
    repeated = {}
    if iterations==32:
        ids = select(folder,sources)
        with (folder/"recheck.jsonl").open() as stream:
            for info,q in placements(catalog,{i:sources[i] for i in ids}):
                if q is None or info["id"] not in ids:
                    continue
                ids.remove(info["id"])
                row = json.loads(next(stream,"null"))
                q["simOptions"] = dict(iterations=750,randomSeed="9241701",useLabeledRands=True)
                require(row and row["request"]==digest(q) and all(row[k]==v for k,v in info.items()),
                        "Wrong recheck profile")
                repeated[info["id"]] = samples(row,750)
            require(not ids and not stream.read(),"Incomplete or duplicate recheck")
    meta,rows = read(folder/"native.jsonl")
    items = json.loads((bundle/"data/items.json").read_bytes())["items"]
    present = {i["id"]:i for i in items if i["id"] in sources}
    require(meta==dict(native=FOREVERSIMS,patch=PATCH,catalog=CATALOG_SHA256,iterations=iterations,
            present={str(k):digest(i) for k,i in present.items()},missing=sorted(sources.keys()-present.keys())),
            "Wrong native item domain")
    presets = dict(controls(bundle,catalog))
    expected = {(spec,ident,NATIVE_SLOTS[index]) for spec,(_,_,_,player) in presets.items()
                if not spec.endswith("-orc-control") for ident in present
                for index in player.eligible_slots(catalog.items[ident])}
    for row in rows:
        key = row["spec"],row["id"],row["slot"]
        require(key in expected,"Unexpected native placement")
        expected.remove(key)
        spec,ident,slot = key
        engine,profile,original,_ = presets[spec]
        gear = original | {slot:ident}
        if slot=="main_hand" and catalog.items[ident].get("handType")==4 and gear.get("off_hand"):
            gear["off_hand"] = 0
        exclusion = ("already equipped" if ident in original.values() else
                     "slot mismatch" if slot not in present[ident]["equipSlots"] else
                     "invalid loadout" if not EquipLimits(catalog.items).valid(gear) else None)
        if "excluded" in row:
            require(row["excluded"]==exclusion or (exclusion is None and
                    (row["excluded"]=="different gear or replay" or
                     (row["excluded"]=="engine rejected" and row.get("reason")))),"Unexpected exclusion")
            exclusions[row["excluded"]] += 1
            continue
        trial = with_gear(engine,profile | dict(iterations=iterations,seed=3241701,duration=120),gear)
        require(not exclusion and row["trial"]==digest(trial),"Wrong native profile")
        require(row["effectCount"]==len(present[row["id"]].get("effects") or []) and
                len(row["placement"])==len(row["trial"])==64,"Missing native evidence")
        native[row["id"]].append(samples(row,iterations))
        right[key] = row
    require(not expected,"Incomplete native screen")
    with (folder/"effects.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        writer = csv.writer(stream,delimiter=";")
        writer.writerow(["ID","Предмет","Источник и NPC","Обработчик WoWSims","Проверок WoWSims",
                         "Различий по профилям и слотам","В каталоге ForeverSims","Проверок ForeverSims",
                         "Различий при снятии текста эффекта"])
        for i in sorted(sources):
            writer.writerow([i,catalog.items[i]["name"]," | ".join(f"{z} / {n}" for z,n in sources[i]),
                             "нет" if i in unverified else "есть",len(primary[i]),sum(primary[i]),
                             "да" if i in present else "нет",len(native.get(i,[])),sum(native[i]) if i in native else ""])
    shared = left.keys() & right.keys()
    different = set()
    states = Counter()
    with (folder/"shared.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        writer = csv.writer(stream,delimiter=";")
        writer.writerow(["ID","Предмет","Специализация","Слот","Снята вторая рука WoWSims",
                         "Различающихся боёв WoWSims","Различающихся боёв ForeverSims",
                         "Изменение только в одном движке"])
        for key in sorted(shared,key=lambda k:(k[1],k[0],k[2])):
            spec,i,slot = key
            a,b = (iterations-data[key]["identicalFights"] for data in (left,right))
            states[("neither","native","primary","both")[2*bool(a)+bool(b)]] += 1
            if bool(a)!=bool(b):
                different.add(i)
            writer.writerow([i,catalog.items[i]["name"],spec,slot,int(left[key]["clear"]),a,b,int(bool(a)!=bool(b))])
    one = {i for i in native if any(primary[i])!=any(native[i])}
    def counts(group):
        return dict(items=len(group),checks=sum(map(len,group.values())),changedItems=sum(map(any,group.values())),
                    changedChecks=sum(map(sum,group.values())))
    result = dict(shared=len(shared),sharedItems=len({k[1] for k in shared}),sharedStates=states,
                  changedInOne=sorted(one),confirmedInShared=sorted(one & different),iterations=iterations,primary=counts(primary),native=counts(native),excluded=exclusions,
                  rechecked=len(repeated),changedRechecks=sorted(i for i,v in repeated.items() if v),
                  missing=len(meta["missing"]),registered=len(primary.keys()-unverified),
                  unregisteredChanged=sorted(i for i in primary.keys() & unverified if any(primary[i])),
                  registeredUnchanged=sorted(i for i in primary.keys()-unverified if not any(primary[i])))
    (folder/"summary.json").write_text(json.dumps(result,indent=2)+"\n")
    print(result)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--iterations",type=int,choices=(32,96,750),default=32)
    audit(**vars(parser.parse_args()))
