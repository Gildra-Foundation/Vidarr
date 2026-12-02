"""Verify actual suffixed ring purchases against independent paired fights and physical listings."""
import argparse
from collections import Counter
from copy import deepcopy
import gzip
from itertools import product
import json
from pathlib import Path
import statistics

from auctions import Buyouts, COPPER_PER_GOLD
from reference_calibrate import CONTROLS, Reference
from variants import MarketCatalog, Variant

RING = 11987
BUDGET = 10000 * COPPER_PER_GOLD
REPORT = Path(__file__).with_name("benchmarks") / "market-ring-suffixes.json.gz"


def samples(engine, profile, choices, catalog):
    ordinary = deepcopy(profile)
    independent = deepcopy(profile)
    equipped = ordinary["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    player = independent["raid"]["parties"][0]["players"][0]
    stats, pseudo = [0]*39, [0]*40
    for slot, s in enumerate(choices,10):
        if not s:
            continue
        variant = Variant(RING,s)
        equipped[slot] = variant.equipment()
        player["equipment"]["items"][slot] = {"id":RING}
        for index,value in catalog.raw_stats(variant).items():
            stats[index] += value
        for index,value in enumerate(catalog.suffixes[s].get("pseudoStats",[])):
            pseudo[index] += value
    player["bonusStats"] = {"stats":stats}
    if any(pseudo):
        player["bonusStats"]["pseudoStats"] = pseudo
    a,b = engine.score(ordinary),engine.score(independent)
    if a != b:
        raise ValueError(f"Different per-fight DPS for ring suffixes {choices}")
    return statistics.mean(a)


def verify(bundle, database, snapshots, full=False):
    catalog = MarketCatalog.load(database)
    base = catalog.items[RING]["scalingOptions"]["0"]
    if base.get("stats") or base["randPropPoints"] != 10:
        raise ValueError("Reference ring changed")
    controls = json.loads(gzip.decompress(CONTROLS.read_bytes()))
    cases = json.loads(gzip.decompress(REPORT.read_bytes()))
    if {(r["spec"],r["house"]) for r in cases} != set(product(controls,(110,111))) or len(cases) != 18:
        raise ValueError("Missing or repeated market control")
    books = {}
    lots = {}
    for house,path in zip((110,111),snapshots,strict=True):
        with gzip.open(path) as src:
            rows = json.load(src)["auctions"]
        book = Buyouts(rows,catalog.resolve)
        lots[house] = {r["id"]:r for r in rows if r["item"]["id"] == RING}
        books[house] = book
        print(house, len(book.by_item), dict(book.counts), flush=True)
    suffixes = sorted(x.suffix for x in books[110].by_item.keys() & books[111].by_item.keys() if x.base == RING)
    if len(suffixes) != 16:
        raise ValueError("Different two-market ring domain")
    for case in cases:
        name,house = case["spec"],case["house"]
        profile = deepcopy(controls[name])
        profile["simOptions"].update(iterations=32,randomSeed=str(case["seed"]))
        profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][10:12] = [{},{}]
        expected = {tuple(r["suffix"]):r for r in case["results"]}
        selected = {tuple(case["best"]["suffix"]), (0,0)}
        if case["value"]:
            selected.add(tuple(case["value"]["suffix"]))
        valid = unavailable = 0
        with Reference(bundle/"score") as engine:
            baseline = statistics.mean(engine.score(profile))
            if baseline != case["baselineDps"]:
                raise ValueError(f"Changed control DPS for {name}")
            for choice in product([0,*suffixes],repeat=2):
                gear = {slot:Variant(RING,s) for slot,s in enumerate(choice,10) if s}
                receipt = books[house].receipt(gear,Counter(),BUDGET)
                item = expected.get(choice)
                if receipt is None and item is None:
                    unavailable += 1
                    continue
                if receipt is None or item is None:
                    raise ValueError(f"Different availability {choice}")
                price,ids = receipt
                if ([[i,lots[house][i]["buyout"]] for i in ids] != item["lots"]
                        or price != item["copper"]):
                    raise ValueError(f"Incorrect physical receipt {house} {choice}")
                if full or choice in selected:
                    dps = samples(engine,profile,choice,catalog)
                    gain = (dps-baseline)*COPPER_PER_GOLD/price if price else None
                    if dps != item["dps"] or gain != item["gainPerGold"]:
                        raise ValueError(f"Incorrect combat result {name} {choice}")
                valid += 1
        best = min(expected.values(),key=lambda x:(-x["dps"],x["copper"],x["suffix"]))
        value = min((x for x in expected.values() if (x["gainPerGold"] or 0)>0),
                    key=lambda x:(-x["gainPerGold"],-x["dps"],x["copper"],x["suffix"]),default=None)
        if (valid,unavailable,best,value) != (case["scored"],case["unavailable"],case["best"],case["value"]):
            raise ValueError(f"Reference winners or domain changed for {name}, {house}")
        print(house,name,valid,flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle",type=Path)
    parser.add_argument("database",type=Path)
    parser.add_argument("snapshots",type=Path,nargs=2)
    parser.add_argument("--full",action="store_true",help="Repeat paired fights for every affordable basket")
    args = parser.parse_args()
    verify(args.bundle,args.database,args.snapshots,args.full)
