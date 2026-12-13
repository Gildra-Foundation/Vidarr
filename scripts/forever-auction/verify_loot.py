"""Replay the actual search winners in an independent WoWSims process."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import statistics

from auctions import Buyouts
from combat_batches import CombatPool
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import demos
from market_search import run, import_request
from reference_calibrate import Reference
from variants import MarketCatalog, CATALOG_SHA256


def verify(bundle, database, report):
    catalog = MarketCatalog.load(database)
    book = Buyouts([])
    add_drops(book,["blackrock-depths","blackrock-spire","dire-maul","stratholme","scholomance"])
    binary = bundle/"score"
    rows = []
    with CombatPool(binary) as pool, Reference(binary) as direct:
        for spec,profile in demos().items():
            control = import_request(deepcopy(profile))
            gear = control["raid"]["parties"][0]["players"][0]["equipment"]["items"]
            original = gear[1]
            control["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            unmodified = statistics.mean(direct.score(control))
            gear[1] = {}
            result = run(pool,deepcopy(control),catalog,book,3,0,[1],"full")
            winner = result["bestDps"]
            if winner["copper"] or winner["lots"] or len(winner["changes"])!=1:
                raise ValueError(f"{spec} missing free upgrade")
            swap, = winner["changes"]
            if swap["slot"]!="Neck" or not swap["sources"]:
                raise ValueError(f"{spec} invalid change")
            baseline = statistics.mean(direct.score(control))
            gear[1] = swap["item"]
            dps = statistics.mean(direct.score(control))
            if abs(dps-winner["dps"])>1e-8 or abs(baseline-result["baselineDps"])>1e-8 or dps<=baseline:
                raise ValueError(f"{spec} inconsistent replay")
            rows.append(dict(spec=spec,unmodified=unmodified,removedForControl=original,baseline=baseline,
                             replay=dps,winner=winner,scored=result["scored"],exhaustive=result["domainExhausted"]))
            print(spec,baseline,dps,flush=True)
            report.write_text(json.dumps(dict(engine=WOWSIMS,catalog=CATALOG_SHA256,iterations=750,seed=3241701,
                                              rows=rows),indent=2)+"\n")
    if len({r["spec"].split("-")[0] for r in rows})!=9:
        raise ValueError("Missing classes")


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    for flag in ("bundle","database","report"):
        parser.add_argument("--"+flag,type=Path,required=True)
    args = parser.parse_args()
    verify(**vars(args))
