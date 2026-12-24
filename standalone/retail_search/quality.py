"""Metrics for one audited search. Candidate rows never count as separate searches."""

from dataclasses import dataclass
from math import ceil, isfinite
from statistics import mean


@dataclass(frozen=True)
class Errors:
    mean: float
    p95: float
    maximum: float

    @classmethod
    def absolute(cls, values):
        ordered = sorted(map(abs, values))
        if not ordered or not all(map(isfinite, ordered)):
            raise ValueError("Invalid error distribution")
        return cls(mean(ordered), ordered[ceil(0.95 * len(ordered)) - 1], ordered[-1])


@dataclass(frozen=True)
class Quality:
    baseline_error_pct: float
    swaps_pct: Errors
    gain_pp: Errors
    retained: bool | None
    top_one_loss_pct: float | None
    hybrid_loss_pct: float | None
    speedup: float


def measure(model, reference, baseline):
    """Use only the common exhaustive screen to value losses, never mixed seeds.

    The exhaustive finalist determines the winner. Its noisy screen score
    may be lower than another finalist's. In that case the measured loss is
    zero. Ties in the reference leave all winner metrics unknown.
    """
    if model["method"] != "model" or reference["method"] != "reference":
        raise ValueError("A fallback cannot validate the model")
    a, b = [run["scores"] for run in (model, reference)]
    if len(a) < 2 or a.keys() != b.keys() or baseline not in a:
        raise ValueError("Need a common baseline and aligned alternatives")
    if any(
        not 0 < row["dps"] < float("inf")
        for scores in [a, b]
        for row in scores.values()
    ):
        raise ValueError("Invalid DPS")
    if any(not 0 < run["total_seconds"] < float("inf") for run in (model, reference)):
        raise ValueError("Invalid elapsed time")

    def relative(scores, key):
        return scores[key]["dps"] / scores[baseline]["dps"]

    errors = {k: 100 * (a[k]["dps"] / b[k]["dps"] - 1) for k in a}
    base = abs(errors.pop(baseline))
    gain = Errors.absolute(100 * (relative(a, k) - relative(b, k)) for k in errors)
    predicted, actual = model["final"], reference["final"]
    retained = top_loss = hybrid_loss = None
    if actual["resolved"]:
        winner = actual["winner"]
        retained = winner in predicted["shortlist"]

        def loss(k):
            return max(0.0, 100 * (1 - b[k]["dps"] / b[winner]["dps"]))

        top_loss = loss(predicted["shortlist"][0])
        if predicted["resolved"]:
            hybrid_loss = loss(predicted["winner"])
    return Quality(
        base,
        Errors.absolute(errors.values()),
        gain,
        retained,
        top_loss,
        hybrid_loss,
        reference["total_seconds"] / model["total_seconds"],
    )


@dataclass(frozen=True)
class LossBounds:
    """Absolute DPS lost to the best member of an independent finalist set."""

    lower: float
    upper: float


def finalist_losses(samples):
    """Simultaneous 99% normal intervals for all pairwise DPS differences.

    Comparing a finalist to itself contributes exactly zero. Taking the
    maximum over other-minus-own differences gives bounds on its loss to
    the best finalist, even when the empirical leader was selected by noise.
    These intervals do not cover candidates excluded before confirmation.
    """
    from math import comb, hypot
    from statistics import NormalDist

    if len(samples) < 2:
        raise ValueError("Need at least two independent finalists")
    z = NormalDist().inv_cdf(1 - 0.01 / (2 * comb(len(samples), 2)))
    result = {}
    for key, candidate in samples.items():
        low = high = 0.0
        for other, competitor in samples.items():
            if key == other:
                continue
            delta = competitor.dps - candidate.dps
            margin = z * hypot(competitor.se, candidate.se)
            low = max(low, delta - margin)
            high = max(high, delta + margin)
        result[key] = LossBounds(low, high)
    return result


def slot_gains(model, reference, rows, axis):
    """Compare every one-slot swap once, oriented by grid order, in pp.

    Rows must be unique. Group by unchanged coordinates so this also
    works on sparse grids. These correlated swaps count as one search.
    """
    from itertools import combinations

    a, b = model["scores"], reference["scores"]
    if (model["method"], reference["method"]) != ("model", "reference"):
        raise ValueError("Expected model and exhaustive reference")
    if a.keys() != b.keys() or set(rows) != a.keys():
        raise ValueError("Misaligned candidates")
    width = len(next(iter(rows.values()), ()))
    if not 0 <= axis < width or len(set(rows.values())) != len(rows):
        raise ValueError("Invalid grid")
    groups = {}
    for key, row in rows.items():
        if len(row) != width or any(
            not 0 < source[key]["dps"] < float("inf") for source in (a, b)
        ):
            raise ValueError("Invalid candidate")
        groups.setdefault(row[:axis] + row[axis + 1 :], []).append(key)
    errors = [
        100 * (a[j]["dps"] / a[i]["dps"] - b[j]["dps"] / b[i]["dps"])
        for group in groups.values()
        for i, j in combinations(group, 2)
    ]
    return len(errors), Errors.absolute(errors)


@dataclass(frozen=True)
class Retention:
    hits: int
    misses: int
    ties: int
    interval95: tuple[float, float] | None

    @property
    def resolved(self):
        return self.hits + self.misses


def retention(searches, *, independent=False):
    """One (search ID, Quality) per search within a spec/scenario.

    Only independent draws from a common population qualify for a binomial
    interval. It describes retention conditional on a resolved reference.
    """
    seen = set()
    hits = misses = ties = 0
    for key, result in searches:
        if key in seen:
            raise ValueError("Repeated search")
        seen.add(key)
        if result.retained is None:
            ties += 1
        elif result.retained is True:
            hits += 1
        elif result.retained is False:
            misses += 1
        else:
            raise ValueError("Unexpected winner outcome")
    if not seen:
        raise ValueError("Empty cohort")
    bounds = None
    if independent and hits + misses:
        bounds = (_lower95(hits, misses), 1.0 - _lower95(misses, hits))
    return Retention(hits, misses, ties, bounds)


def _lower95(hits, misses):
    """Lower endpoint of the two-sided exact Clopper-Pearson interval."""
    from math import exp, fsum, lgamma, log, log1p

    if hits == 0:
        return 0.0
    if misses == 0:
        return 0.025 ** (1 / hits)
    n = hits + misses
    # Invert P(X >= hits) = .025. Use the shorter tail in log space.
    upper = hits > misses
    indices = range(hits, n + 1) if upper else range(hits)
    coeff = [lgamma(n + 1) - lgamma(k + 1) - lgamma(n - k + 1) for k in indices]
    lo, hi = 0.0, 1.0
    for _ in range(52):
        p = (lo + hi) / 2
        a, b = log(p), log1p(-p)
        tail = fsum(exp(c + k * a + (n - k) * b) for k, c in zip(indices, coeff))
        if tail < 0.025 if upper else tail > 0.975:
            lo = p
        else:
            hi = p
    return lo
