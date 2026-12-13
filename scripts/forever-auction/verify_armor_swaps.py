"""Measure single-slot armor changes on DEV and reproduce both engines independently."""
import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
import statistics

from auctions import Buyouts
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import demos, import_request
from native_loot import compare
from player_gear import PlayerGear, SLOTS
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import FIELDS, check, preset, require, run

CONTROLS = {
    "warrior-fury": (3,"scholomance",18689),
    "rogue-combat": (3,"scholomance",18689),
    "paladin-retribution": (3,"scholomance",18689),
    "druid-balance": (7,"the-drowned-city",274605),
    "shaman-elemental": (7,"the-drowned-city",274605),
}


def control(spec, slot):
    request = deepcopy(demos()[spec])
    request["raid"]["parties"][0]["players"][0]["equipment"]["items"][slot] = {}
    return request


def capture(reports, before):
    rows = []
    for spec,(slot,zone,ident) in CONTROLS.items():
        job = run(dict(profile=control(spec,slot),source="loot",mode="full",locations=[zone],slots=[slot]))
        check(job["bestDps"],job)
        change, = job["bestDps"]["changes"]
        require(change["item"]=={"id":ident} and change["oldItem"]=={} and
                change["slot"]==SLOTS[slot] and change["acquisition"]=="loot","Unexpected armor winner")
        if before or spec=="rogue-combat":
            require(job["native"]=={"unsupported":True},"Unexpected bonus armor estimate")
        else:
            preset(job,spec,"bestDps","native")
        rows.append(dict(spec=spec,foreignGuestHTTP=404,**{k:job[k] for k in FIELDS}))
        print(spec,job["bestDps"]["gain"],job["native"].get("gain","declined"),flush=True)
    name = "forever-armor-before.json" if before else "forever-armor-dev.json"
    (reports/name).write_text(json.dumps(rows,indent=2)+"\n")


def replay(reports,database,reference,native):
    catalog = MarketCatalog.load(database)
    previous = json.loads((reports/"forever-armor-before.json").read_bytes())
    current = json.loads((reports/"forever-armor-dev.json").read_bytes())
    require([r["spec"] for r in previous]==[r["spec"] for r in current]==list(CONTROLS),"Missing control")
    verified = []
    with Reference(reference/"score") as engine:
        for old,row in zip(previous,current,strict=True):
            spec = row["spec"]
            index,zone,ident = CONTROLS[spec]
            winner = row["bestDps"]
            check(winner,row)
            change, = winner["changes"]
            require(row==old|{"native":row["native"],"revision":row["revision"]} and
                    old["revision"]!=row["revision"] and old["native"]=={"unsupported":True} and
                    row["engineRevision"]==WOWSIMS and row["mode"]=="full" and row["domainExhausted"]
                    and row["slots"]==[index] and row["locations"]==[zone] and row["scored"]==2
                    and change["item"]=={"id":ident} and change["oldItem"]=={} and change["slot"]==SLOTS[index]
                    and change["acquisition"]=="loot" and not winner["lots"],"Changed primary control")
            request = import_request(control(spec,index))
            player = PlayerGear(request,catalog)
            request["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            trial = deepcopy(request)
            trial["raid"]["parties"][0]["players"][0]["equipment"]["items"][index] = {"id":ident}
            before,after = engine.score(request),engine.score(trial)
            delta = [a-b for b,a in zip(before,after,strict=True)]
            values = [statistics.mean(before),statistics.mean(after),statistics.mean(delta),
                      statistics.stdev(delta)/math.sqrt(len(delta))]
            actual = [row["baselineDps"],winner["dps"],winner["gain"],winner["gainStandardError"]]
            require(len(delta)==750 and all(math.isclose(a,b,abs_tol=1e-8,rel_tol=0)
                    for a,b in zip(values,actual,strict=True)),"WoWSims mismatch")
            book = Buyouts([])
            add_drops(book,[zone],player.faction)
            try:
                result = compare(native,spec,player,book,winner["changes"],winner=winner,
                                 budget=0,slots=[index],verify=True)
            except ValueError as exc:
                if spec!="rogue-combat" or str(exc)!="Unverified bonus armor placement":
                    raise
                result = {"unsupported":True}
            else:
                require(spec!="rogue-combat","Unverified conversion")
                preset(row,spec,"bestDps","native")
            require(json.loads(json.dumps(result))==row["native"],"Native replay mismatch")
            verified.append(dict(spec=spec,goal="bestDps",changes={str(index):change["item"]},baseline=values[0],dps=values[1],gain=values[2],
                                 standardError=values[3],presetCheck=result))
            print(spec,values[2],result.get("gain","declined"),flush=True)
    proof = dict(engine=WOWSIMS,revision=current[0]["revision"],iterations=750,seed=3241701,rows=verified)
    (reports/"forever-armor-replay.json").write_text(json.dumps(proof,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("before","dev","replay"))
    parser.add_argument("--reports",required=True,type=Path)
    for name in ("database","reference","native"):
        parser.add_argument("--"+name,type=Path)
    args = parser.parse_args()
    if args.action=="replay":
        if not (args.database and args.reference and args.native):
            parser.error("Replay requires the database and both engines")
        replay(args.reports,args.database,args.reference,args.native)
    else:
        capture(args.reports,args.action=="before")
