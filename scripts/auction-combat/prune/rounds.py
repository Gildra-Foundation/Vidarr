"""Offline-only. A confidence margin is never a certificate on the unseen tail."""
from collections import Counter
import json
import math
from pathlib import Path
import sys
from equivalence import bench, retail

STEPS = (100, 200, 350, 500, 750)


def cutoff(delta, peak, rate, cost, strict, card, warmup=0):
    if strict or card:
        return 750
    for n in STEPS[:-1]:
        block = delta[:n-warmup]
        size = len(block)
        mean = math.fsum(block)/size
        residual = math.fsum((x-mean)**2 for x in block)
        noise = math.sqrt(residual/(size*(size-1)))
        drift = abs(math.fsum(block[size//2:])/(size-size//2)-mean)
        upper = mean + 4*noise + drift
        if upper < peak and (cost == 0 or upper < rate*cost):
            return n
    return 750


def forever_rows(path):
    report, ledger = map(json.loads, path.read_bytes().splitlines())
    if report["cold"]["scored"] != len(ledger)+1:
        raise ValueError("coverage")
    for base, scores, dps, cost, gear, current, efficient, answer in ledger:
        if len(gear) != 17 or len(scores) != 750 or len(base) != 750:
            raise ValueError("shape")
        rate = efficient[0]/10000 if efficient else 0
        yield ([x-y for x, y in zip(scores, base)], current[0]-dps, rate, cost,
               bool(answer and answer[0]), bool(answer and answer[1]), False)


def retail_rows(path):
    rows = [r for r in retail(path) if r["score"]["iterations"] == 750]
    base = rows[0]
    if base["slots"] or len(rows) < 2:
        raise ValueError("need a baseline")
    peak = rate = 0.
    for r in rows[1:]:
        cost = r["cost"]
        if cost <= 0 or r["slots"] != 1:
            raise ValueError("expected paid singles")
        a, b = base["score"], r["score"]
        gain = b["dps"]-a["dps"]
        confirmed = gain > 1.96*math.hypot(a["dpsError"], b["dpsError"])
        diff = [x-y for (_, x), (_, y) in zip(r["trace"][1:], base["trace"][1:], strict=True)]
        # Keep equal DPS and equal efficiency as potential receipt improvements.
        yield diff, peak, rate, cost, gain >= peak, confirmed and gain/cost >= rate, True
        peak = max(peak, gain)
        if confirmed:
            rate = max(rate, gain/cost)


def replay(rows, active, strict):
    stages = Counter()
    wins = value = cards = requests = 0
    for d, peak, rate, cost, best, cheap, card in rows:
        stop = cutoff(d, peak, rate, cost, strict, strict and card, int(card)) if active else 750
        stages[stop] += 1
        requests += (STEPS.index(stop)+1 if active and not strict else 1)
        if stop < 750:
            wins += best
            value += cheap
            cards += card
    # Logical waves assume exact continuation, before scheduling or warmup costs.
    return [requests, sum(n*v for n, v in stages.items()), wins, value, cards, [stages[n] for n in STEPS]]


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        path = Path(arg)
        rows = list(retail_rows(path) if path.name.startswith("r-") else forever_rows(path))
        for strict in (True, False):
            bench(path.name+(" exact" if strict else " risk"), lambda active: replay(rows, active, strict))
