"""Measure capped hit/expertise and compare weapon-local stat increments on two concrete gear sets per class."""
import argparse
from copy import deepcopy
import gzip
import json
from pathlib import Path
import math
import statistics

from auctions import Buyouts
from market_jobs import demos
from player_gear import EMPTY, PlayerGear, Worn
from reference_calibrate import FIELDS, Reference, perturb
from slot_ratings import write_archive
from variants import MarketCatalog


def pick(profile,catalog,snap):
    player=PlayerGear(profile,catalog)
    market=Buyouts(snap["auctions"],catalog.resolve)
    main=catalog.items[player.original[14].base]
    choices=[]
    for identity in market.by_item:
        item=catalog.items[identity.base]
        if identity.suffix or item.get("weaponType")==main.get("weaponType") or 14 not in player.eligible_slots(item):
            continue
        gear=list(player.original)
        gear[14]=Worn(identity.base)
        if item.get("handType")==4:
            gear[15]=EMPTY
        if not player.valid(gear):
            continue
        receipt=player.receipt(gear,market,100_000_000)
        if not receipt or not receipt[0]:
            continue
        cost,lots=receipt
        choices.append((-item["scalingOptions"]["0"].get("ilvl",0),cost,identity.base,lots,gear))
    _,price,base,lots,gear=min(choices)
    return dict(item=base,name=catalog.items[base]["name"],price=price,lots=list(lots),house=snap["house"],
                timestamp=snap["updated"],originalType=main["weaponType"],replacementType=catalog.items[base]["weaponType"],
                hands=[w.proto() for w in gear[14:16]])


def measure(scorer,profile,choice):
    stats=dict(FIELDS)
    out=[]
    for replacement in (False,True):
        for seed in (5721031,5971031):
            req=deepcopy(profile)
            req["simOptions"]=dict(iterations=48,randomSeed=str(seed),useLabeledRands=True)
            hands=req["raid"]["parties"][0]["players"][0]["equipment"]["items"]
            if replacement:
                hands[14:16]=choice["hands"]
            baseline=scorer.score(req)
            for name in ("StatAgility","StatStrength","StatIntellect","StatHitRating","StatExpertiseRating"):
                idx=stats[name]
                offsets=(0,600) if name in ("StatHitRating","StatExpertiseRating") else (0,)
                for offset in offsets:
                    trial=perturb(req,idx,offset) if offset else req
                    before=scorer.score(trial) if offset else baseline
                    after=scorer.score(perturb(trial,idx,10))
                    for hand in (14,15):
                        if hands[hand].get("id") and scorer.score(perturb(trial,idx,10,hand))!=after:
                            raise ValueError(f"{name} depends on hand {hand}, gear {choice['item']}, seed {seed}")
                    differences=[(b-a)/10 for a,b in zip(before,after,strict=True)]
                    out.append(dict(weapon="auction" if replacement else "owned",seed=seed,stat=name,
                          preadded=offset,dpsPerUnit=statistics.mean(differences),
                          standardError=statistics.stdev(differences)/math.sqrt(len(before)),
                          identicalFights=differences.count(0),hands=[h for h in (14,15) if hands[h].get("id")]))
    return out


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ("engine","database","archive"):
        parser.add_argument(k,type=Path)
    parser.add_argument("--markets",nargs=2,type=Path,help="Frozen EU Alliance 111 and Horde 113 snapshots")
    args=parser.parse_args()
    catalog=MarketCatalog.load(args.database)
    if args.markets:
        snapshots={}
        for path in args.markets:
            with gzip.open(path) as f:
                snapshot=json.load(f)
                snapshots[snapshot["house"]]=snapshot
    else:
        with gzip.open(args.archive) as f:
            expected=json.load(f)
    cases={}
    with Reference(args.engine) as sim:
        for name,profile in demos().items():
            if args.markets:
                house=111 if PlayerGear(profile,catalog).faction==1 else 113
                chosen=pick(profile,catalog,snapshots[house])
            else:
                chosen=expected[name]["weapon"]
            cases[name]=dict(weapon=chosen,rows=measure(sim,profile,chosen))
            print(name,len(cases[name]["rows"]),flush=True)
    if args.markets:
        write_archive(args.archive,cases)
    elif expected!=cases:
        raise SystemExit("Weapon-context or cap measurements differ")
