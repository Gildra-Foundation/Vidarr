"""Reconcile separate main-hand probes and export only exact zero-attack trials."""
import argparse
import csv
import json
from pathlib import Path

from calibrate import digest
from native_justice import PATCH
from native_mainhand_events import project
from native_regen import REVISIONS
from native_utility import ENCOUNTER
from variants import MarketCatalog
from verify_dev_gear import require
from verify_mainhand_events import ITEMS, SPECS, placements, registrations

META = dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER)
MELEE = {("rogue-combat",12590),("warrior-fury",9478)}


def read(folder,name):
    header,*body = [json.loads(line) for line in (folder/(name+".jsonl")).read_text().splitlines()]
    return header,body


def primary_check(row,positive):
    require(row["positive"] is positive and row["slot"]==14 and not row["clear"] and row["hits"]>0
            and row["samples"]==750 and type(row["main"]) is int and 0<=row["main"]<=row["hits"]
            and (row["main"]>0)==positive and (row["full"]!=row["stripped"])==positive
            and (row["ranged"]>0)==(row["spec"]=="hunter-marksmanship"),"Unexpected main-hand counters")


def native_check(row,positive):
    require(row["positive"] is positive and row["starts"]==750 and type(row["attempts"]) is int
            and row["attempts"]>=0 and (row["attempts"]>0)==positive
            and row["after"]==row["observed"]==row["restored"],"Unexpected native melee event or result")


def export(database,checkout,remaining,folder):
    catalog = MarketCatalog.load(database)
    registry = registrations(checkout,catalog,remaining)
    primary,native,skips = {},{},{}
    for part in (0,1):
        header,body = read(folder,f"main{part}")
        require(header==dict(revision=META["reference"],catalog=META["catalog"],part=part,
                             registry={str(k):v for k,v in registry.items()}),"Incorrect registration data")
        for r in body:
            key = r["spec"],r["id"]
            require(key not in primary and ITEMS.index(r["id"])%2==part,"Duplicate or misplaced profile")
            primary_check(r,key in MELEE)
            primary[key] = r
        header,body = read(folder,f"native{part}")
        require(header==META | dict(part=part),"Incorrect native header")
        for r in body:
            spec,i = key = r["spec"],r["id"]
            require(key not in native and key not in skips and ITEMS.index(i)%2==part,"Duplicate native profile")
            if "excluded" in r:
                require(r["excluded"]==f"Item {i} cannot be equipped in Main Hand by {spec.split('-')[0].title()}.",
                        "Unexpected exclusion")
                skips[key] = r["excluded"]
                continue
            native_check(r,key in MELEE)
            info = registry[i]
            require(r["item"]==info["item"] and r["row"]==digest(project(catalog,i,info["spell"],info["ppm"])),
                    "Different source item or projection")
            native[key] = r
    domain = set()
    for data,q in placements(catalog,ITEMS):
        key = data["spec"],data["id"]
        if not q or data["slot"]!=14 or data["clear"] or (key not in MELEE and key[0] not in SPECS):
            continue
        q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
        require(key in primary and primary[key]["request"]==digest(q),"Changed primary request")
        domain.add(key)
    require(primary.keys()==domain and len(domain)==82 and native.keys()|skips.keys()==domain-{("warrior-fury",9478)}
            and ("rogue-combat",12590) in native,"Incomplete positive controls or profile coverage")
    rows = []
    with (folder/"placements.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        writer = csv.writer(stream,delimiter=";")
        writer.writerow(["ID","Предмет","Специализация","Эффект","Удары правой рукой","Дальние атаки",
                         "Попытки ближнего боя ForeverSims","Исключение"])
        for spec,i in sorted(domain-MELEE):
            key = spec,i
            info = registry[i]
            r = native.get(key,{})
            writer.writerow([i,catalog.items[i]["name"],spec,info["spell"],primary[key]["main"],
                             primary[key]["ranged"],r.get("attempts",""),skips.get(key,"")])
            if r:
                rows.append([spec,i,info["spell"],info["ppm"],r["item"],r["row"],r["trial"],r["after"]])
    (folder/"table.json").write_text(json.dumps(META | dict(rows=rows),indent=2)+"\n")
    print(len({r[1] for r in rows}),len(rows),len(skips))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","checkout","remaining","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    export(**vars(parser.parse_args()))
