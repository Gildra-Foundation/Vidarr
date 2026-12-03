"""Check both recommendations on held-out neck/ring buyouts, including exact lot receipts."""
import argparse
from itertools import product
import gzip
import json
from pathlib import Path
import statistics
import tempfile

from auctions import Buyouts
from combat_batches import CombatPool
from market_jobs import Jobs, WeightCache, demos
from market_search import run, import_request
from player_gear import PlayerGear, Worn
from variants import MarketCatalog


def check(engine, catalog, name, snapshots, cache):
    profile = import_request(demos()[name])
    slots = (1,10)
    items = profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    for slot in slots:
        items[slot] = {}
    player = PlayerGear(profile,catalog)
    for snapshot in snapshots:
        book = Buyouts(snapshot["auctions"],catalog.resolve)
        allowed = {s:{v for v in book.by_item if s in player.eligible_slots(catalog.items[v.base])} for s in slots}
        assert [len(x) for x in allowed.values()]==[2,2]
        def search(mode):
            return run(engine,profile,catalog,book,player.faction,100_000_000,slots,mode,
                       seed=8560219,allowed=allowed,weight_cache=cache)
        quick = search("quick")
        full = search("full")
        assert full["domainExhausted"] and full["scored"]==9
        # Independently enumerate all four buyouts plus the two empty choices.
        # Reconstruct prices directly from the snapshot, without market receipts.
        gear = []
        for s in slots:
            choices = [(Worn(),0,())]
            for row in snapshot["auctions"]:
                v,_ = catalog.resolve(row["item"])
                if v in allowed[s]:
                    choices.append((Worn(v.base,v.suffix),row["buyout"],(row["id"],)))
            gear.append(choices)
        trials = []
        for left,right in product(*gear):
            req = import_request(profile)
            req["simOptions"] = dict(iterations=750,randomSeed="8560219",useLabeledRands=True)
            equipped = req["raid"]["parties"][0]["players"][0]["equipment"]["items"]
            equipped[1],equipped[10] = left[0].proto(),right[0].proto()
            trials.append((req,left[1]+right[1],tuple(sorted(left[2]+right[2])),(left[0],right[0])))
        scores = engine.score_many([r[0] for r in trials])
        rows = [(statistics.mean(y),cost,ids,g) for y,(_,cost,ids,g) in zip(scores,trials,strict=True)]
        baseline = rows[0][0]
        best = min(rows,key=lambda r:(-r[0],r[1],r[3]))
        value = min((r for r in rows if r[1] and r[0]>baseline),
                    key=lambda r:(-(r[0]-baseline)*10000/r[1],-r[0],r[1],r[3]),default=None)
        for key,expected in (("bestDps",best),("bestValue",value)):
            winner = full[key]
            assert (winner is None)==(expected is None)
            if winner:
                assert (winner["dps"],winner["copper"],tuple(winner["lots"]))==expected[:3]
                costs = {lot["id"]:lot["buyout"] for lot in snapshot["auctions"]}
                assert len(set(winner["lots"]))==len(winner["lots"])
                assert sum(costs[i] for i in winner["lots"])==winner["copper"]<=100_000_000
                if key=="bestValue":
                    assert winner["gain"]>0 and winner["gainPerGold"]==winner["gain"]*10000/winner["copper"]
            assert winner==quick[key],(name,snapshot["date"],key,winner,quick[key])
        yield dict(profile=name,date=snapshot["date"],full=full["scored"],preview=quick["previewCount"],
                   curveFights=quick.get("curveFights",0),cornerFights=quick["cornerFights"],
                   simulationFights=quick["simulationFights"],seconds=quick["elapsedSeconds"],
                   dps=quick["bestDps"]["dps"],lots=quick["bestDps"]["lots"],
                   valueLots=quick["bestValue"]["lots"] if quick["bestValue"] else None)


if __name__=="__main__":
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("database",type=Path)
    cmd.add_argument("binary",type=Path)
    args = cmd.parse_args()
    catalog = MarketCatalog.load(args.database)
    with gzip.open(Path(__file__).parent/"benchmarks/curve-markets.json.gz") as stream:
        cases = json.load(stream)
    assert len(cases)==9
    with CombatPool(args.binary) as engine, tempfile.TemporaryDirectory() as state:
        jobs = Jobs(state,"control")
        jobs.initialize()
        for name,snapshots in cases.items():
            for row in check(engine,catalog,name,snapshots,WeightCache(jobs,name,"control")):
                print(json.dumps(row),flush=True)
