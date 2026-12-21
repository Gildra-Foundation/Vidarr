"""Measure paired DPS gains on a held-out, affordable set with positive copper costs."""
from itertools import combinations
from math import isfinite
from statistics import median


def evaluate(observed, forecast, prices):
    rows = list(zip(observed, forecast, prices, strict=True))
    if len(rows) < 2 or any(not all(map(isfinite, r)) or r[2] <= 0 for r in rows):
        raise ValueError("Invalid held-out comparisons")
    errors = [abs(a-b) for a,b,_ in rows]
    pairs = inversions = ties = 0
    for (a,x,_), (b,y,_) in combinations(rows, 2):
        if a == b:
            continue
        pairs += 1
        if x == y:
            ties += 1
        elif (x < y) != (a < b):
            inversions += 1
    if not pairs:
        raise ValueError("No distinguishable observations")

    def winners(column, objective):
        values = [r[column] / r[2] if objective == "value" else r[column] for r in rows]
        highest = max(values)
        if highest <= 0:
            return {None}  # do not buy
        return {i for i, v in enumerate(values) if v == highest}

    # A forecast tie is safe only when every possible tie break is correct.
    misses = [key for key in ("dps", "value") if not winners(1,key) <= winners(0,key)]
    return dict(count=len(rows), comparable=pairs, inversions=inversions, ties=ties,
                ranking_error=(inversions + .5*ties)/pairs, median_absolute_error=median(errors),
                misses=misses)


def passes(baseline, trial):
    """Require the accuracy threshold on every specialization before rollout."""
    if not baseline or baseline.keys() != trial.keys():
        return False
    for spec, old in baseline.items():
        new = trial[spec]
        if set(new["misses"]) - set(old["misses"]):
            return False
        improved = False
        for metric in ("median_absolute_error", "ranking_error"):
            a,b = old[metric], new[metric]
            if not (0 <= b <= a and isfinite(a)):
                return False
            improved |= a > 0 and b <= .9*a
        if not improved:
            return False
    return True
