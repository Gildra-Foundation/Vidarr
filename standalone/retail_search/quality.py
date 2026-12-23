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
