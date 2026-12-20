"""Measure real DEV-style scoring, including calibration and continued sample streams."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import resource
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "forever-auction"))
from combat_batches import CombatPool
from gear_core import pin_catalog, require_library
from improvements import market_book
from market_jobs import demos
from market_search import precalculate, run
from variants import MarketCatalog


def digest(obj):
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


class Meter(CombatPool):
    """Keep CombatPool's seed offsets, sample reuse, odd batch splitting and pipe count."""

    def __init__(self, binary, ledger=None):
        self.ledger = ledger
        super().__init__(binary)
        self.records = []
        self.calls = Counter()
        self.elapsed = Counter()
        self.fights = Counter()
        self.stage = "profile"

    def update(self, progress):
        self.stage = progress["stage"]

    def score_many(self, requests):
        key = digest(requests)
        start = time.perf_counter()
        answers = super().score_many(requests)
        self.elapsed[self.stage] += time.perf_counter() - start
        if self.ledger is not None:
            for request, values in zip(requests, answers, strict=True):
                self.ledger.record(request, values)
        self.fights[self.stage] += sum(map(len, answers))
        self.calls.update(map(len, answers))
        self.records.append((key, digest(answers)))
        return answers

    def score(self, request):
        return self.score_many([request])[0]


class PrivateCache:
    """No disk, other owners or releases. A new instance per measurement."""
    def __init__(self):
        self.weights = {}
        self.samples = {}

    def get_weights(self, key):
        return self.weights.get(key)

    def put_weights(self, key, values):
        self.weights[key] = json.loads(json.dumps(values, allow_nan=False))

    def get_fights(self, keys):
        return {k: self.samples[k] for k in keys if k in self.samples}

    def put_fights(self, samples):
        self.samples.update(samples)


def combat_cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime+usage.ru_stime


def trial(args, profile, catalog, snapshot, cache, trace=None, ledger=None):
    before = combat_cpu()
    start = time.perf_counter()
    book = market_book(snapshot, catalog, args.enhanced, encoded=args.encoded)
    ready = time.perf_counter()
    with Meter(args.binary, ledger) as engine:
        result = run(engine, profile, catalog, book, house_faction={111: 1, 113: 2}[snapshot["house"]],
                     budget=args.gold * 10_000, direct_small=True, mode=args.mode, weight_cache=cache,
                     slots=args.slots, publish=engine.update)
    end = time.perf_counter()
    if trace is not None:
        trace.extend(engine.records)
    keys = ("bestDps", "bestValue", "baselineDps", "scored", "visited", "domainSize",
            "domainExhausted", "candidatesPerSlot", "cut32", "cut100")
    leaders = {key: {k: row[k] for k in ("dps","copper","gain","gainStandardError","gainPerGold")}
               for key in ("bestDps","bestValue") if (row:=result.get(key))}
    if args.mode == "full" and not result["domainExhausted"]:
        raise ValueError("Incomplete full search")
    return dict(domainSize=result["domainSize"], exhausted=result["domainExhausted"],
                visited=result["visited"], scored=result["scored"], combatCpu=round(combat_cpu()-before,4),leaders=leaders,result=digest([result[k] for k in keys]), samples=digest(engine.records),
                batches=len(engine.records), series={str(n):count for n,count in engine.calls.items()},
                marketSeconds=round(ready-start, 4), totalSeconds=round(end-start, 4),
                stages={k: round(v, 4) for k, v in engine.elapsed.items()},
                allFights=sum(engine.fights.values()), byStage=engine.fights,
                searchFights=result["simulationFights"], cacheHits=result["cacheHits"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("database", type=Path)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--demo", default="warrior-fury", choices=demos().keys())
    parser.add_argument("--gold", type=int, default=10_000)
    parser.add_argument("--slots", type=int, nargs="+")
    parser.add_argument("--mode", choices=("quick", "full"), default="quick")
    parser.add_argument("--enhanced", action="store_true")
    parser.add_argument("--expected", type=Path)
    parser.add_argument("--once", choices=("cold","prepare"), help="One isolated cold run or real idle calibration and click")
    parser.add_argument("--empty-neck", action="store_true")
    args = parser.parse_args()
    require_library()
    profile = demos()[args.demo]
    if args.empty_neck:
        profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][1] = {}
    catalog = MarketCatalog.load(args.database)
    with gzip.open(args.snapshot) as stream:
        snapshot = json.load(stream)
    args.encoded = json.dumps(snapshot, separators=(",", ":")).encode()
    report = {"inputs": digest([profile, snapshot, args.gold, args.slots, args.mode, args.enhanced])}
    cache = PrivateCache()
    with pin_catalog(catalog):
        if args.once=="prepare":
            if args.slots or not args.gold:
                parser.error("Use a positive gold budget and all slots for the preparation control")
            start = time.perf_counter()
            with Meter(args.binary) as engine:
                fights = precalculate(engine,profile,catalog,None,cache,True)
            report["prepare"] = dict(seconds=round(time.perf_counter()-start,4), fights=fights)
            other = []
            report["click"] = trial(args, profile, catalog, snapshot, cache, other)
            if args.expected:
                reference = json.loads(args.expected.read_text())
                if (report["inputs"]!=reference["inputs"] or
                    report["click"]["result"]!=reference["cold"]["result"] or
                    report["click"]["allFights"]+fights!=reference["cold"]["allFights"] or
                    digest(other[:1]+engine.records+other[1:])!=reference["cold"]["samples"]):
                    raise ValueError("Prepared and fresh searches diverge")
            print(json.dumps(report, allow_nan=False))
            return
        report["cold"] = trial(args, profile, catalog, snapshot, cache)
        if args.once=="cold":
            if args.expected:
                reference = json.loads(args.expected.read_text())
                if report["inputs"]!=reference["inputs"] or any(
                        report["cold"][key]!=reference["cold"][key] for key in ("result","samples","allFights","series")):
                    raise ValueError("Cold run diverged")
            print(json.dumps(report, allow_nan=False))
            return
        cache.samples.clear()
        report["warmWeights"] = trial(args, profile, catalog, snapshot, cache)
        report["warm"] = trial(args, profile, catalog, snapshot, cache)
    for mode in ("cold", "warmWeights", "warm"):
        if report[mode]["result"] != report["cold"]["result"]:
            raise ValueError(f"{mode} results diverge")
    if args.expected:
        reference = json.loads(args.expected.read_text())
        if reference["inputs"] != report["inputs"]:
            raise ValueError("Wrong auction or profile")
        for mode in ("cold", "warmWeights", "warm"):
            for key in ("result", "samples", "allFights", "series", "batches", "cacheHits"):
                if report[mode][key] != reference[mode][key]:
                    raise ValueError(f"{mode} differs on {key}")
    print(json.dumps(report, allow_nan=False))


if __name__ == "__main__":
    main()
