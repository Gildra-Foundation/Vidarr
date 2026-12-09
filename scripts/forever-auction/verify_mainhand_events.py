"""Measure main-hand events on legal casts and ranged rotations with positive controls."""
import argparse
from copy import deepcopy
import csv
import hashlib
import json
from pathlib import Path
import re
from statistics import mean
import subprocess

from calibrate import digest
from inventory import WOWSIMS
from loot_sources import locations
from reference_calibrate import Reference
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require
from verify_remaining_effects import placements

ITEMS = (9379,9475,9478,9639,10761,10772,10797,10803,10804,11086,11635,11744,11803,
         11809,11817,12582,12583,12590,12969,13348,13983,14531,14541,17730,17752,17766,274484)
SPECS = ("druid-balance","hunter-marksmanship","mage-fire","priest-shadow","shaman-elemental","warlock-destruction")
SOURCE = "sim/common/forever/stat_bonus_procs_auto_gen.go"
REMAINING = "f759201aa1df9a2b0f4e1c4d7581dbbd4a56541f08a462033fb07b97526f9696"


def registrations(checkout,catalog,remaining):
    raw = remaining.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==REMAINING,"Unexpected coverage")
    ids = {int(r[0]) for r in list(csv.reader(raw.decode("utf-8-sig").splitlines(),delimiter=";"))[1:]}
    source = subprocess.check_output(["git","-C",str(checkout),"show",WOWSIMS+":"+SOURCE]).decode()
    lines = source.splitlines()
    result = {}
    for n,line in enumerate(lines):
        match = re.fullmatch(r'\s*shared\.NewSpellData\w*Proc\(shared\.SpellDataProc\{TriggerSpellID: (\d+), (?:BuffSpellID: \d+, )?IsWeaponProc: true\},',line)
        if not match or lines[n+1].strip()!="[]shared.ItemVariant{":
            continue
        for variant in lines[n+2:]:
            if variant.strip()=="})":
                break
            entry = re.match(r'^\s*\{ItemID: (\d+),',variant)
            if not entry or int(entry[1]) not in ITEMS:
                continue
            i = int(entry[1])
            item = catalog.items[i]
            effect, = item["itemEffects"]
            rate = item["procRate"]
            sources = sorted([k,d["npcId"]] for k,z in locations().items() for d in z["drops"] if d["id"]==i)
            require(sources and i in ids and i not in result and int(match[1])==effect["buffId"]
                    and rate==dict(kind=1,status=3 if i in (11635,12583,12969,14531,17752) else 1,rate=effect["proc"]["ppm"]) and rate["rate"]>0,
                    f"Unverified trigger {i}")
            result[i] = dict(line=n+1,spell=effect["buffId"],ppm=rate["rate"],status=rate["status"],sources=sources,item=digest(item))
    require(result.keys()==set(ITEMS),f"Missing registrations {set(ITEMS)-result.keys()}")
    return result


def events(probe,q,expected):
    probe.worker.stdin.write(json.dumps(q)+"\n")
    probe.worker.stdin.flush()
    result = json.loads(probe.worker.stdout.readline())
    require(result.pop("scores")==expected and result["hits"]>0 and
            all(type(result[k]) is int and 0<=result[k]<=result["hits"] for k in ("main","ranged")),
            "Different scores or invalid event counters")
    return result


def run(database,checkout,remaining,reference,probe,report,part):
    for folder in (reference,probe):
        require((folder/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Different WoWSims")
    catalog = MarketCatalog.load(database)
    registry = registrations(checkout,catalog,remaining)
    with (Reference(reference/"score") as direct, Reference(reference/"score-effect") as stripped,
          Reference(probe/"score-attack") as counted, report.open("x") as stream):
        def emit(obj):
            stream.write(json.dumps(obj,separators=(",",":"),allow_nan=False)+"\n")
            stream.flush()
        emit(dict(revision=WOWSIMS,catalog=CATALOG_SHA256,registry=registry,part=part))
        for info,q in placements(catalog,ITEMS):
            spec,i = info["spec"],info["id"]
            positive = (spec,i) in (("rogue-combat",12590),("warrior-fury",9478))
            if info["slot"]!=14 or (not positive and spec not in SPECS) or q is None or info["clear"]:
                continue
            if part!=ITEMS.index(i)%2:
                continue
            q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            full = direct.score(q)
            counters = events(counted,q,full)
            clone = deepcopy(q)
            clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][14]["id"] += 82000000
            plain = stripped.score(clone)
            require(len(full)==len(plain)==750 and min(full+plain)>0,"Incomplete controls")
            if positive:
                require(counters["main"]>0 and full!=plain,"Inactive positive control")
            emit(info|counters|dict(positive=positive,request=digest(q),samples=len(full),full=digest(full),
                                     stripped=digest(plain),dps=mean(full)))
            print(spec,i,counters["main"],counters["ranged"],full==plain,flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","checkout","remaining","reference","probe","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--part",type=int,choices=(0,1),required=True)
    run(**vars(parser.parse_args()))
