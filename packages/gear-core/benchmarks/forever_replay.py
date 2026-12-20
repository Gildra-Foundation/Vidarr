"""Record real fights once and compare selection work on an identical private snapshot."""
import argparse
from contextlib import nullcontext
import gzip
import hashlib
import json
from pathlib import Path
import statistics
import time

from combat_batches import CombatPool
from improvements import market_book
from market_jobs import demos
from market_search import run
from variants import MarketCatalog


def fingerprint(obj):
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


class Fights:
    def __init__(self, engine, trace):
        self.engine = engine
        self.trace = trace
        self.calls = 0
        self.seconds = 0

    def score_many(self, requests):
        start = time.perf_counter()
        key = fingerprint(requests)
        if self.engine:
            samples = self.engine.score_many(requests)
            self.trace.append([key, samples])
        else:
            if self.calls >= len(self.trace) or self.trace[self.calls][0] != key:
                raise RuntimeError(f"Different combat input at batch {self.calls}")
            samples = self.trace[self.calls][1]
        self.calls += 1
        self.seconds += time.perf_counter() - start
        return samples

    def score(self, request):
        return self.score_many([request])[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--record", type=Path, help="WoWSims score executable")
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--pinned", action="store_true", help="Pass the bytes already saved in the queue")
    parser.add_argument("--standby", action="store_true", help="Preload the immutable catalog like the DEV standby process")
    parser.add_argument("--demo",choices=list(demos()),default="warrior-fury")
    parser.add_argument("--case", choices=["all", "neck", "paid", "enhanced"], default="all")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("Expected positive repetitions")
    if args.record and args.trace.exists():
        parser.error("Use a new private trace path")
    catalog = MarketCatalog.load(args.database)
    profile = demos()[args.demo]
    with gzip.open(args.snapshot) as stream:
        snapshot = json.load(stream)
    options = dict(encoded=json.dumps(snapshot,separators=(",",":")).encode()) if args.pinned else {}
    # Pinned EU normal snapshots used by this comparison, cross-checked with
    # the official auction directory. Never bypass the profile faction check.
    faction = {111:1,113:2}.get(snapshot.get("house"))
    if faction is None:
        raise ValueError("Unverified benchmark house")
    params = dict(house_faction=faction, budget=100_000_000, direct_small=True)
    if args.case == "enhanced":
        params.update(mode="full", budget=10_000, slots=[16])
    elif args.case != "all":
        profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][1] = {}
        params["slots"] = [1]
        if args.case == "neck":
            params.update(mode="full", budget=10_000)
    if args.record:
        data = {"inputs": fingerprint([profile, params, snapshot]), "batches": []}
    else:
        with gzip.open(args.trace) as stream:
            data = json.load(stream)
        if data["inputs"] != fingerprint([profile, params, snapshot]):
            raise ValueError("Wrong market, search parameters or profile")
    times = []
    if args.standby:
        from gear_core import pin_catalog
    begin = time.perf_counter()
    with (pin_catalog(catalog) if args.standby else nullcontext()), (CombatPool(args.record) if args.record else nullcontext()) as engine:
        prepared = time.perf_counter() - begin
        for i in range(1 if args.record else 1 + args.repeat):
            scorer = Fights(engine, data["batches"])
            start = time.perf_counter()
            book = market_book(snapshot, catalog, args.case=="enhanced", **options)
            ready = time.perf_counter()
            result = run(scorer, profile, catalog, book, **params)
            end = time.perf_counter()
            if scorer.calls != len(data["batches"]):
                raise RuntimeError("Missing fight requests")
            keys = ("bestDps", "bestValue", "baselineDps", "simulationFights", "scored", "visited",
                    "cut32", "cut100", "domainSize", "domainExhausted", "candidatesPerSlot")
            actual = {k: result[k] for k in keys}
            # Receipts use tuples in-process and arrays on the wire. Compare wire values.
            actual = json.loads(json.dumps(actual, allow_nan=False))
            if args.record:
                data["expected"] = actual
                with gzip.open(args.trace, "xt") as stream:
                    json.dump(data, stream, allow_nan=False)
            elif actual != data["expected"]:
                raise RuntimeError(f"Different fields: {[k for k in keys if actual[k]!=data['expected'][k]]}")
            if args.record or i:
                times.append([ready-start, end-ready-scorer.seconds, scorer.seconds, end-start])
    labels = ["bookMs", "searchMs", "scorerIncludingTraceMs", "totalMs"]
    print(json.dumps(dict(case=args.case, demo=args.demo, catalogStartupMs=round(prepared*1000,3), batches=scorer.calls, fights=result["simulationFights"],
                          results=fingerprint(actual), lots=len(snapshot["auctions"]), trials=len(times),
                          **{k: round(statistics.median(v)*1000, 3) for k,v in zip(labels,zip(*times))})))


if __name__ == "__main__":
    main()
