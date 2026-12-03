"""Reproduce the two website winners by independently buying and fighting each available trinket."""
import argparse
from collections import Counter
from itertools import combinations
from copy import deepcopy
import gzip
import hashlib
import json
from pathlib import Path
import math
import statistics

from market_jobs import demos
from player_gear import SLOTS
from reference_calibrate import Reference
from variants import MarketCatalog
from slot_ratings import write_archive
from inventory import WOWSIMS

SLOT = 12
BUDGET = 100_000_000


def export(directory):
    directory.mkdir(exist_ok=True,parents=True)
    for name,profile in demos().items():
        items=profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
        # The imported control character has two empty trinket slots. Its other gear and rotation are intact.
        items[SLOT:SLOT+2]=[{},{}]
        (directory/(name+".json")).write_text(json.dumps(profile))


def verify(catalog,scorer,profile,result,snap,slot=SLOT,budget=BUDGET):
    if (result["state"]!="done" or result["mode"]!="full" or not result["domainExhausted"]
            or result["marketUpdated"]!=snap["updated"] or result["house"]!=snap["house"]
            or result["budgetCopper"]!=budget or result["slots"]!=[slot]):
        raise ValueError("Wrong result scope, price snapshot or completion state")
    req=deepcopy(profile)
    p=req["raid"]["parties"][0]["players"][0]
    raw=p["equipment"]["items"]
    assert raw[slot]=={} and (slot!=SLOT or raw[SLOT+1]=={})
    req["simOptions"]=dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
    baseline=statistics.mean(scorer.score(req))
    cls_name=p["class"]
    from player_gear import RULES
    cls=next(r for k,r in RULES["classes"].items() if cls_name in (k,r["id"]))
    race=p["race"]
    race_name=next(k for k,v in RULES["races"].items() if race in (k,v))
    faction=RULES["factions"][race_name]
    professions={RULES["professions"].get(p.get(k),p.get(k)) for k in ("profession1","profession2")}
    prices={}
    for lot in snap["auctions"]:
        item=catalog.items.get(lot["item"]["id"])
        if not item or item.get("type")!={1:2,SLOT:12}[slot] or not 0<lot.get("buyout",0)<=budget:
            continue
        if ((item.get("classAllowlist") and cls["id"] not in item["classAllowlist"])
                or item.get("reqLvl",0)>60 or item.get("factionRestriction",0) not in (0,faction)
                or item.get("requiredProfession") and item["requiredProfession"] not in professions):
            continue
        identity,_=catalog.resolve(lot["item"])
        if identity:
            purchase=lot["buyout"],lot["id"]
            prices[identity]=min(prices.get(identity,purchase),purchase)
    trials=[dict(dps=baseline,copper=0,lots=[],gainPerGold=None,gear=[0,0])]
    for identity,(copper,lot_id) in prices.items():
        raw[slot]=identity.equipment()
        dps=statistics.mean(scorer.score(req))
        gain=dps-baseline
        trials.append(dict(dps=dps,copper=copper,lots=[lot_id],gainPerGold=gain*10000/copper if gain>0 else None,
                           gear=[identity.base,identity.suffix]))
    best=min(trials,key=lambda t:(-t["dps"],t["copper"],t["gear"]))
    value=min((t for t in trials if t["gainPerGold"] is not None),
              key=lambda t:(-t["gainPerGold"],-t["dps"],t["copper"],t["gear"]),default=None)
    if result["scored"]!=len(trials) or result["visited"]!=len(trials):
        raise ValueError("Market coverage differs from independent enumeration")
    for field,winner in (("bestDps",best),("bestValue",value)):
        actual=result[field]
        if winner is None:
            assert actual is None
            continue
        assert actual["copper"]==winner["copper"] and actual["lots"]==winner["lots"]
        assert math.isclose(actual["dps"],winner["dps"],abs_tol=1e-10,rel_tol=0)
        if winner["gainPerGold"] is not None:
            assert math.isclose(actual["gainPerGold"],winner["gainPerGold"],abs_tol=1e-12,rel_tol=0)
        if actual["changes"]:
            item=actual["changes"][0]["item"]
            assert actual["changes"][0]["slot"]==SLOTS[slot] and [item["id"],item.get("randomSuffix",0)]==winner["gear"]
    return dict(house=result["house"],marketUpdated=snap["updated"],scored=len(trials),baseline=baseline,
                bestDps=best,bestValue=value,elapsedSeconds=result["elapsedSeconds"],fights=result["simulationFights"])


def quick_winners(catalog,scorer,report,snap):
    """Independently equip each website winner and reconstruct the cheapest actual whole-lot receipt."""
    result=report["quick"]
    if (result["marketUpdated"]!=snap["updated"] or result["house"]!=snap["house"] or result["mode"]!="quick"
            or result["state"]!="done" or result.get("visited",result["scored"])!=72
            or result["scored"]+result.get("cut32",0)+result.get("cut100",0)!=72 or len(result["slots"])!=17
            or not result["weightsReused"] or result["weightFights"] or len(result["weights"])!=78):
        raise ValueError("Wrong fast-run scope or stale snapshot")
    profile=demos()["mage-fire"]
    profile["simOptions"]=dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
    stats=scorer.score(profile)
    baseline=statistics.mean(stats)
    def instance(item):
        return item.get("id",0),item.get("randomSuffix",0),item.get("enchant",0)
    original=profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    purchases={}
    for name in ("bestDps","bestValue"):
        expected=result[name]
        if expected is None:
            continue
        req=deepcopy(profile)
        gear=req["raid"]["parties"][0]["players"][0]["equipment"]["items"]
        for change in expected["changes"]:
            gear[SLOTS.index(change["slot"])]=change["item"]
        missing=Counter(map(instance,gear))-Counter(map(instance,original))
        total,ids=0,[]
        for (base,suffix,enchant),copies in missing.items():
            if not base:
                continue
            assert not enchant
            lots=[]
            for row in snap["auctions"]:
                if row["item"]["id"]==base and row.get("buyout",0)>0:
                    variant,_=catalog.resolve(row["item"])
                    if variant and variant.suffix==suffix:
                        lots.append((row["id"],row["buyout"],row["quantity"]))
            choices=((sum(l[1] for l in group),sorted(l[0] for l in group))
                    for n in range(1,copies+1) for group in combinations(lots,n) if sum(l[2] for l in group)>=copies)
            cost,selected=min(choices)
            total+=cost
            ids.extend(selected)
        assert sorted(ids)==expected["lots"] and total==expected["copper"] and total<=result["budgetCopper"]
        samples=scorer.score(req)
        damage=statistics.mean(samples)
        assert math.isclose(damage,expected["dps"],abs_tol=1e-10,rel_tol=0)
        gain=damage-baseline
        assert math.isclose(gain,expected["gain"],abs_tol=1e-10,rel_tol=0)
        if name=="bestValue":
            assert math.isclose(gain*10000/total,expected["gainPerGold"],abs_tol=1e-12,rel_tol=0)
        purchases[name]=dict(dps=damage,gain=gain,copper=total,lots=sorted(ids),changes=expected["changes"])
    return dict(baselineDps=baseline,marketUpdated=snap["updated"],house=snap["house"],scored=result["scored"],
                domainSize=result["domainSize"],seconds=report["seconds"],compute=result["elapsedSeconds"],
                weightFights=result["weightFights"],stoppedAfter=report["stop"]["scored"],winners=purchases)


def archive(directory,database,destination):
    """Keep the original trinket listings and each receipt, without player/session identifiers."""
    catalog=MarketCatalog.load(database)
    markets,cases={},{}
    for name in sorted(demos()):
        profile=json.loads((directory/"profiles"/(name+".json")).read_bytes())
        result=json.loads((directory/"results"/(name+".json")).read_bytes())
        proof=json.loads((directory/"independent"/(name+".json")).read_bytes())
        with gzip.open(directory/"snapshots"/(name+".gz")) as f:
            raw=f.read()
        snap=json.loads(raw)
        digest=hashlib.sha256(raw).hexdigest()
        if digest not in markets:
            rows=snap.pop("auctions")
            markets[digest]=dict(snap,listingCount=len(rows),auctions=[r for r in rows
                                  if catalog.items.get(r["item"]["id"],{}).get("type")==12])
        if proof["scored"]!=result["scored"] or result["bestDps"]["dps"]!=proof["bestDps"]["dps"]:
            raise ValueError("Missing or stale independent replay on "+name)
        keep=("stage","mode","slots","scored","visited","state","domainExhausted","iterations","seed","weightFights",
              "marketUpdated","house","budgetCopper","bestDps","bestValue","elapsedSeconds","simulationFights","browser","revision")
        cases[name]=dict(market=digest,result={k:result[k] for k in keep},oracle=proof,
              weights=len(result["weights"]),profileHash=hashlib.sha256(json.dumps(profile,sort_keys=True).encode()).hexdigest())
    write_archive(destination,dict(engine=WOWSIMS,cases=cases,markets=markets))


def replay(archive_path,catalog,sim):
    with gzip.open(archive_path) as f:
        proof=json.load(f)
    if proof["engine"]!=WOWSIMS or set(proof["cases"])!=set(demos()):
        raise ValueError("Incorrect engine or class coverage")
    for name,profile in demos().items():
        profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][SLOT:SLOT+2]=[{},{}]
        case=proof["cases"][name]
        assert hashlib.sha256(json.dumps(profile,sort_keys=True).encode()).hexdigest()==case["profileHash"]
        report=verify(catalog,sim,profile,case["result"],proof["markets"][case["market"]])
        assert report==case["oracle"]
        print(name,report["scored"],flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    cmd=parser.add_subparsers(dest="action",required=True)
    cmd.add_parser("profiles").add_argument("directory",type=Path)
    verify_args=cmd.add_parser("verify")
    for key in ("database","engine","profile","result","snapshot"):
        verify_args.add_argument(key,type=Path)
    save=cmd.add_parser("archive")
    for key in ("directory","database","output"):
        save.add_argument(key,type=Path)
    check=cmd.add_parser("replay")
    for key in ("database","engine","archive"):
        check.add_argument(key,type=Path)
    quick=cmd.add_parser("quick")
    for key in ("database","engine","result","snapshot"):
        quick.add_argument(key,type=Path)
    qs=cmd.add_parser("replay-quick")
    for key in ("database","engine","archive"):
        qs.add_argument(key,type=Path)
    trade=cmd.add_parser("replay-value")
    for key in ("database","engine","archive"):
        trade.add_argument(key,type=Path)
    args=parser.parse_args()
    if args.action=="profiles":
        export(args.directory)
    elif args.action=="archive":
        archive(args.directory,args.database,args.output)
    elif args.action=="replay":
        with Reference(args.engine) as sim:
            replay(args.archive,MarketCatalog.load(args.database),sim)
    elif args.action=="replay-value":
        with gzip.open(args.archive) as f, Reference(args.engine) as sim:
            proof=json.load(f)
            p=demos()["druid-balance"]
            p["raid"]["parties"][0]["players"][0]["equipment"]["items"][1]={}
            result=proof["result"]
            report=verify(MarketCatalog.load(args.database),sim,p,result,proof["snapshot"],1,result["budgetCopper"])
            assert report["bestDps"]["lots"]!=report["bestValue"]["lots"]
            print(report["scored"],report["bestDps"]["lots"],report["bestValue"]["lots"])
    elif args.action=="replay-quick":
        with gzip.open(args.archive) as f, Reference(args.engine) as sim:
            proof=json.load(f)
            actual=quick_winners(MarketCatalog.load(args.database),sim,proof["report"],proof["snapshot"])
            assert actual==proof["oracle"]
            print("Both purchased loadouts and their receipts match the dev result")
    elif args.action=="quick":
        with gzip.open(args.snapshot) as f, Reference(args.engine) as sim:
            print(json.dumps(quick_winners(MarketCatalog.load(args.database),sim,json.loads(args.result.read_bytes()),json.load(f)),
                             allow_nan=False))
    else:
        catalog=MarketCatalog.load(args.database)
        with gzip.open(args.snapshot) as f, Reference(args.engine) as engine:
            print(json.dumps(verify(catalog,engine,json.loads(args.profile.read_bytes()),
                                    json.loads(args.result.read_bytes()),json.load(f)),allow_nan=False))
