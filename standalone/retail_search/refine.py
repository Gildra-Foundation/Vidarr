"""Model-only shortlist refinement. No reference scores or SimC callbacks."""

from math import hypot, isfinite


def shortlist(scores, rescore, size=5):
    """Repeat the model near the cutoff with a fresh seed.

    Two combined standard errors are a budget heuristic, not a coverage
    guarantee. Reusing seeds across candidates correlates their errors.
    """
    if type(size) is not int or size < 1 or not scores:
        raise ValueError("Invalid shortlist")

    def rank(samples):
        for row in samples.values():
            if not (
                type(row["n"]) is int
                and row["n"] >= 2
                and isfinite(row["dps"])
                and row["dps"] > 0
                and isfinite(row["se"])
                and row["se"] >= 0
            ):
                raise ValueError("Invalid model estimate")
        return sorted(samples, key=lambda k: -samples[k]["dps"])

    order = rank(scores)
    k = min(size, len(order))
    cutoff = scores[order[k - 1]]
    candidates = [
        i
        for i in order
        if cutoff["dps"] - scores[i]["dps"] <= 2 * hypot(cutoff["se"], scores[i]["se"])
    ]
    if len(candidates) == k:
        return order[:k], {}
    refined = dict(zip(candidates, rescore(candidates), strict=True))
    for i, row in refined.items():
        if row["n"] <= scores[i]["n"] or row["seed"] == scores[i]["seed"]:
            raise ValueError("Expected more trials with an independent seed")
    return rank(refined)[:k], refined
