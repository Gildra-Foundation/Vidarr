"""Cross-check each tie and the full shortlist from the after-change receipts."""

from collections import Counter, defaultdict
import csv
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
DATA = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
STATS = ["crit", "haste", "mastery", "vers"]
KEY = ["snapshot", "realm", "kit"]


def read(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


def require(ok, label):
    if not ok:
        raise ValueError(label)


def key(row):
    return tuple(row[k] for k in KEY)


def check():
    order_cases = read(HERE.parent / "ancestral-ties/orders.csv")
    order = {tuple(int(row[k]) for k in "CHMV"): row["order"] for row in order_cases}
    require(len(order) == len(order_cases) == 256, "initial rating orders")
    prior = read(HERE.parent / "ancestral-market-cutoffs/cutoffs.csv")
    data = read(DATA / "markets.csv")
    require(len(prior) == len(data) == 84, "requests")
    for a, b in zip(prior, data, strict=True):
        require(all(a[k] == b[k] for k in a), key(a))
    pairs = read(DATA / "pairs.csv")
    tied = defaultdict(set)
    lots = {}
    changed = Counter()
    choices = Counter()
    require(len(pairs) == 2291, "ties")
    for p in pairs:
        market = key(p)
        local = int(p["local"])
        require(local > 0 and local not in tied[market], p)
        tied[market].add(local)
        lots[market, local] = (market[1], market[2], p["head"], p["chest"])
        ratings = [int(p[k]) for k in STATS]
        values = sorted(set(ratings))
        ranks = tuple(values.index(v) for v in ratings)
        expected = order[ranks]
        selected = "".join("CHMV"[int(p[k])] for k in ("first", "second", "third"))
        require(selected == expected[:3], p)
        require(sorted(ratings)[1] == sorted(ratings)[2], p)
        actual, control, other = (float(p[k]) for k in ("actual", "control", "other"))
        require(
            control > 0
            and actual > 0
            and other > 0
            and abs(actual - control) / control < 1e-12,
            p,
        )
        changed[market] += int(abs(other - control) > 1e-10 * control)
        choices[selected[:2]] += 1
    require(len(tied) == 65, "previously rejected")
    require(set(tied) <= set(map(key, data)), "market key")
    placements = Counter()
    top = 0
    with_tie = 0
    first = 0
    for r in data:
        market = key(r)
        require(
            len(tied[market]) == int(r["ties"])
            and changed[market] == int(r["distinct"]),
            market,
        )
        require(0 <= float(r["max_relative_error"]) < 1e-12, market)
        ids = [int(i) for i in r["top5"].split()]
        require(
            len(set(ids)) == len(ids) == 5
            and min(ids) > 0
            and max(ids) < int(r["unique"]),
            market,
        )
        require(max(tied[market], default=0) < int(r["unique"]), market)
        overlap = tied[market].intersection(ids)
        require(len(overlap) == int(r["in_top5"]), market)
        for i in overlap:
            placements[(*lots[market, i], ids.index(i) + 1)] += 1
        top += len(overlap)
        with_tie += bool(overlap)
        first += ids[0] in overlap
    print(
        "requests",
        len(data),
        "unique",
        sum(int(r["unique"]) for r in data),
        "ties",
        len(pairs),
    )
    print(
        "max relative priority error", max(float(r["max_relative_error"]) for r in data)
    )
    print("distinguishable from swapped second stat", sum(changed.values()))
    print(
        "ties in shortlists",
        top,
        "affected requests",
        with_tie,
        "leading priority",
        first,
    )
    print("ordered pair counts", sorted(choices.items()))
    print("realm kit head chest rank and occurrences", sorted(placements.items()))


if __name__ == "__main__":
    check()
