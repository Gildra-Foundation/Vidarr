"""Small exact regression grid with original EU111 listings and public characters."""
from contextlib import nullcontext
import gzip
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import forever_control as c
from combat_batches import Battles


def check(binary, database, market):
    c.require_library()
    catalog = c.MarketCatalog.load(database)
    with gzip.open(market) as stream:
        snapshot = json.load(stream)
    if snapshot["house"] != 111:
        raise ValueError("use the frozen EU111 capture")
    snapshot["auctions"] = [r for r in snapshot["auctions"] if
                            r["item"].get("id") in (12025, 12034) and
                            r["item"].get("bonus_lists") == [12725]]
    original = Battles.measure
    ledger = []
    def capture(self, gears, n, encounter=None):
        scores = original(self, gears, n, encounter)
        ledger.append((gears, n, scores))
        return scores
    with c.pin_catalog(catalog), patch.object(Battles, "measure", capture):
        for name in ("warrior-fury", "mage-fire", "priest-shadow"):
            profile = c.demos()[name]
            profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][1] = {}
            for targets in (1, 3):
                for seed in range(3241701, 3241704):
                    encounter = dict(scenario="aoe" if targets > 1 else "single-target",
                                     targets=targets, fightLengthSeconds=120)
                    reference = None
                    counts = []
                    for active in (False, True):
                        ledger.clear()
                        book = c.market_book(snapshot, catalog, True)
                        with c.Meter(binary) as meter, (nullcontext() if active else
                                 patch("combat_batches.allowed", return_value=False)):
                            result = c.run(meter, profile, catalog, book, 1, 40000, slots=[1], mode="full",
                                           iterations=750, seed=seed, primary=encounter, direct_small=True,
                                           weight_cache=c.PrivateCache(), publish=meter.update)
                        if not result["domainExhausted"] or result["scored"] != 3:
                            raise ValueError("incomplete exact search")
                        public = [result[k] for k in ("bestDps", "bestValue", "baselineDps", "scored", "visited",
                                                      "domainSize", "candidatesPerSlot", "cut32", "cut100")]
                        if reference is not None and reference != (public, ledger):
                            raise ValueError("changed samples or receipts")
                        reference = public, list(ledger)
                        counts.append(sum(meter.fights.values()))
                    if counts != [2250, 1500 if name == "warrior-fury" else 2250]:
                        raise ValueError(("gate", counts))
                    print(name, targets, seed, *counts, flush=True)


if __name__ == "__main__":
    check(*map(Path, sys.argv[1:]))
