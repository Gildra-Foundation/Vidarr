"""Measure additive stat ranking against held-out fights for all baskets in each market control."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gzip
from itertools import product
import json
import math
from pathlib import Path
import statistics

from auctions import Buyouts, COPPER_PER_GOLD, equipment, with_gear
from calibrate import Scorer
from slot_ratings import provenance, write_archive
from verify_auctions import read_catalog

SEEDS = (1134101, 1429101)
PER_SEED = 375


def winners(entries):
    # Input maps basket -> (gain, cost). Gain is relative to the same current gear.
    dps = min(entries, key=lambda ids: (-entries[ids][0], entries[ids][1], ids))
    value = min((ids for ids,(gain,cost) in entries.items() if gain > 0 and cost > 0),
                default=None, key=lambda ids: (-entries[ids][0] / entries[ids][1],
                                                -entries[ids][0], entries[ids][1], ids))
    return dict(maxDps=dps, gainPerGold=value)


def compare(case, market, bundle, native):
    spec, profile = case["spec"], case["profile"]
    engine = "paladin" if spec.startswith("paladin-") else "spec"
    original = equipment(engine, profile)
    slots = case["results"]["slots"]
    domain = [[0, *case["options"][s]] for s in slots]
    book = Buyouts(market["lots"])
    budget = case["budgetCopper"]
    owned = Counter(i for i in original.values() if i)
    weights = case["weights"]
    costs, estimates, trials = {}, {}, {}
    for ids in product(*domain):
        gear = dict(original, **dict(zip(slots,ids,strict=True)))
        receipt = book.receipt(gear,owned,budget)
        if receipt is None:
            continue
        costs[ids] = receipt[0]
        trials[ids] = with_gear(engine,profile,gear)
        estimates[ids] = sum(weights[s]*v for i in ids if i for s,v in native[i]["stats"].items())
    if len(trials) != case["results"]["counts"]["scored"]:
        raise ValueError(f"{spec} budget or class domain changed")
    baseline = tuple(original.get(s,0) for s in slots)
    # This fixture starts every search slot empty; estimates therefore are gains over baseline.
    if any(baseline) or costs[baseline] != 0:
        raise ValueError("Expected controls with empty search slots")
    predictions = winners({ids:(estimates[ids],cost) for ids,cost in costs.items()})
    shortlist = case["results"]
    small = dict(maxDps=tuple(shortlist["bestDps"]["choice"]),
                 gainPerGold=tuple(shortlist["bestValue"]["choice"]) if shortlist["bestValue"] else None)
    all_scores = {ids:[] for ids in costs}
    with Scorer(bundle) as scorer:
        for seed in SEEDS:
            for ids,p in trials.items():
                res = scorer.score(engine,dict(p,seed=seed,iterations=PER_SEED))
                all_scores[ids].extend(res["scores"])
    base = all_scores[baseline]
    gain = {ids:statistics.mean(samples)-statistics.mean(base) for ids,samples in all_scores.items()}
    confirmed = winners({ids:(gain[ids],cost) for ids,cost in costs.items()})
    diagnostics = {}
    for metric, truth in confirmed.items():
        comp = []
        for source, chosen in (("weights",predictions[metric]),("64fights",small[metric])):
            if chosen is None or truth is None:
                comp.append(dict(source=source, sameBasket=truth == chosen))
                continue
            def objective(ids):
                if metric == "maxDps":
                    return all_scores[ids]
                return [(s-b)*COPPER_PER_GOLD / costs[ids] for s,b in zip(all_scores[ids],base,strict=True)]
            paired = [a-b for a,b in zip(objective(truth),objective(chosen),strict=True)]
            loss = statistics.mean(paired)
            se = statistics.stdev(paired) / math.sqrt(len(paired))
            comp.append(dict(source=source,sameBasket=truth==chosen, meanObjectiveLoss=loss,
                             pairedStdError=se, lossBySeed=[statistics.mean(paired[i:i+PER_SEED])
                                                          for i in range(0,len(paired),PER_SEED)]))
        diagnostics[metric] = comp
    return dict(spec=spec,house=case["house"],slotOrder=slots,modelPrediction=predictions,original64=small,
                independent750=confirmed,diagnostics=diagnostics,
                baskets=[dict(choice=ids,copper=costs[ids],predictedGain=estimates[ids],
                              simulatedGain=gain[ids],dps=statistics.mean(all_scores[ids]))
                         for ids in sorted(costs)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("bundle","db","markets","controls","output"):
        parser.add_argument(field,type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    _,native,_ = read_catalog(args.bundle,args.db)
    cases = json.loads(gzip.decompress(args.controls.read_bytes()))
    if cases["binaryAndData"] != provenance(args.bundle):
        raise ValueError("Control engine version mismatch")
    markets = {m["house"]:m for m in json.loads(gzip.decompress(args.markets.read_bytes()))}
    def run(c):
        row = compare(c,markets[c["house"]],args.bundle,native)
        print(row["house"],row["spec"],len(row["baskets"]),flush=True)
        return row
    with ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(run,cases["cases"]))
    result = dict(seeds=SEEDS,fightsPerSeed=PER_SEED,binaryAndData=cases["binaryAndData"],cases=rows)
    if args.check:
        if json.loads(json.dumps(result)) != json.loads(gzip.decompress(args.output.read_bytes())):
            raise ValueError("Held-out rankings differ")
    else:
        write_archive(args.output,result)


if __name__ == "__main__":
    main()
