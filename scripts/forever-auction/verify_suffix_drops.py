"""Cross-check each possible conditional roll with independent stat injection."""
import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from auctions import Buyouts
from inventory import WOWSIMS
from loot_sources import add_drops, conditional_drops
from player_gear import PlayerGear, Worn, SLOTS
from reference_calibrate import Reference
from suffix_drops import OUTPUT, audit
from variants import CATALOG_SHA256, MarketCatalog, Variant
from verify_drop_equipment import ITERATIONS, profiles


def injected(request,slot,variant,catalog):
    control=deepcopy(request)
    player=control["raid"]["parties"][0]["players"][0]
    if player.get("bonusStats"):
        raise ValueError("Control must start without injected stats")
    player["equipment"]["items"][slot]={"id":variant.base}
    stats=[0]*39
    base=catalog.raw_stats(Variant(variant.base))
    for k,value in catalog.raw_stats(variant).items():
        stats[k]=value-base.get(k,0)
    bonuses={"stats":stats}
    pseudo=catalog.suffixes[variant.suffix].get("pseudoStats")
    if pseudo:
        bonuses["pseudoStats"]=pseudo
    player["bonusStats"]=bonuses
    return control


def verify(bundle,database,report):
    catalog=MarketCatalog.load(database)
    if audit(database)!=json.loads(OUTPUT.read_bytes()):
        raise ValueError("Stale random property data")
    book=Buyouts([])
    add_drops(book,sorted(conditional_drops()),random_properties=True)
    players=dict(profiles(catalog))
    used=Counter()
    rows=[]
    with Reference(bundle/"score") as engine, Reference(bundle/"score") as control:
        for variant,routes in sorted(book.drops.items()):
            if not variant.suffix:
                continue
            candidates=[]
            for name,p in players.items():
                for slot in p.eligible_slots(catalog.items[variant.base]):
                    gear=list(p.original)
                    gear[slot]=Worn(variant.base,variant.suffix)
                    if p.valid(gear) and p.receipt(gear,book,0)==(0,()):
                        candidates.append((used[name],name,slot,gear))
            _,name,slot,gear=min(candidates)
            p=players[name]
            scores=p.fight(engine,gear)
            if PlayerGear(p.request,catalog).original!=tuple(gear):
                raise ValueError(f"Lost suffix on {variant}")
            other=control.score(injected(p.request,slot,variant,catalog))
            if scores!=other or not all(v>0 for v in scores):
                raise ValueError(f"Different samples {variant} {name} {scores} {other}")
            used[name]+=1
            rows.append(dict(id=variant.base,suffix=variant.suffix,profile=name,slot=SLOTS[slot],
                             routes=[[r["location"],r["npcId"]] for r in routes],
                             sampleHash=hashlib.sha256(json.dumps(scores).encode()).hexdigest()))
            if len(rows)%100==0:
                print(len(rows),flush=True)
    report.write_text(json.dumps(dict(engine=WOWSIMS,catalog=CATALOG_SHA256,iterations=ITERATIONS,
        scope="Structural check only. No roll odds or ranking inferred.",profiles=used,rows=rows),indent=2)+"\n")
    print(len(rows),"independent stat controls passed")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for k in ("bundle","database","report"):
        parser.add_argument("--"+k,required=True,type=Path)
    verify(**vars(parser.parse_args()))
