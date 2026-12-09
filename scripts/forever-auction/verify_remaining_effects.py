"""Screen remaining effects on legal WoWSims profiles. Equal samples cannot prove absence."""
import argparse
from copy import deepcopy
import csv
import json
from pathlib import Path

from calibrate import digest, paired
from inventory import WOWSIMS
from loot_sources import locations
from market_jobs import demos, import_request
from player_gear import PlayerGear, Worn
from reference_calibrate import Reference
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require


def pool(remaining,catalog):
    with remaining.open(encoding="utf-8-sig",newline="") as stream:
        entries = list(csv.reader(stream,delimiter=";"))[1:]
    ids = {int(r[0]) for r in entries if r[4]}
    sources = {i:[] for i in ids}
    for zone,data in locations().items():
        for drop in data["drops"]:
            if drop["id"] in ids:
                sources[drop["id"]].append([zone,drop["npcId"]])
    require(len(ids)==157 and all(sources.values()),"Different effect domain")
    for row in entries:
        ident = int(row[0])
        if ident in ids:
            buffs = {e["buffId"] for e in catalog.items[ident]["itemEffects"]}
            require(buffs==set(map(int,row[4].split(" | "))),"Different effects")
    return sources


def placements(catalog,sources):
    for spec,raw in sorted(demos().items()):
        q = import_request(deepcopy(raw))
        player = PlayerGear(q,catalog)
        for ident in sorted(sources):
            for slot in player.eligible_slots(catalog.items[ident]):
                gear = list(player.original)
                gear[slot] = Worn(ident)
                clear = slot==14 and catalog.items[ident].get("handType")==4 and bool(gear[15].base)
                if clear:
                    gear[15] = Worn()
                info = dict(spec=spec,id=ident,slot=slot,clear=clear)
                if not player.valid(gear):
                    yield info,None
                    continue
                request = deepcopy(q)
                pack = request["raid"]["parties"][0]["players"][0]["equipment"]["items"]
                pack[slot] = {"id":ident}
                if clear:
                    pack[15] = {}
                require(tuple(gear)==tuple(PlayerGear(request,catalog).original),"Changed placement")
                yield info,request


def run(database,bundle,remaining,report,iterations,part):
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Different WoWSims")
    catalog = MarketCatalog.load(database)
    sources = pool(remaining,catalog)
    with (Reference(bundle/"score") as direct,Reference(bundle/"score-effect") as probe,
          report.open("x") as stream):
        def emit(row):
            stream.write(json.dumps(row,separators=(",",":"),allow_nan=False)+"\n")
            stream.flush()
        emit(dict(catalog=CATALOG_SHA256,reference=WOWSIMS,iterations=iterations,part=part,sources=sources))
        for index,(info,q) in enumerate(placements(catalog,sources)):
            if index%2!=part:
                continue
            if q is None:
                emit(info | dict(excluded="invalid loadout"))
                continue
            q["simOptions"] = dict(iterations=iterations,randomSeed="3241701",useLabeledRands=True)
            clone = deepcopy(q)
            clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][info["slot"]]["id"] += 82000000
            full = direct.score(q)
            original = probe.score(q)
            stripped = probe.score(clone)
            require(full==original and min(full+stripped)>0,"Control changed primary simulation")
            emit(info | dict(request=digest(q),full=digest(full),original=digest(original),
                             stripped=digest(stripped),**paired(stripped,full,1)))
    print("PASS",part,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","remaining","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--iterations",type=int,choices=(32,96,750),default=32)
    parser.add_argument("--part",type=int,choices=(0,1),required=True)
    run(**vars(parser.parse_args()))
