"""Shared ranking boundary. Numerical models never receive reference results."""

from concurrent.futures import ThreadPoolExecutor
from math import isfinite
from time import perf_counter
from .final import verify
from . import paired


class Unsupported(Exception):
    """Signal that the entire candidate set needs an external screen."""


def search(
    keys,
    score,
    simulate,
    *,
    seed,
    budgets,
    reference_n,
    workers,
    split=False,
    paired_block=None,
    baseline=None,
):
    start = perf_counter()
    keys = list(keys)
    method, scores, shortlist = screen(
        keys,
        score,
        simulate,
        seed=seed,
        reference_n=reference_n,
        workers=workers,
        baseline=baseline,
    )
    screen_end = perf_counter()
    if paired_block is None:
        final = verify(
            shortlist,
            simulate,
            budgets,
            seed + len(keys),
            split=split,
            baseline=baseline,
        )
    else:
        if baseline is not None:
            raise ValueError("Separate baseline unavailable in paired mode")
        if split:
            raise ValueError("Cannot split paired blocks")
        final = paired.verify(
            shortlist, simulate, budgets, seed + len(keys), paired_block
        )
    return dict(
        method=method,
        scores=scores,
        screen_seconds=screen_end - start,
        final=final,
        total_seconds=perf_counter() - start,
    )


def screen(keys, score, simulate, *, seed, reference_n, workers, baseline=None):
    """Rank candidates only. A simulator final is still required."""
    keys = list(keys)
    if baseline is not None and (baseline not in keys or len(keys) < 2):
        raise ValueError("Expected a baseline and at least one purchase")
    if not keys or len(set(keys)) != len(keys):
        raise ValueError("Invalid candidate set")
    try:
        if score is None:
            raise Unsupported("reference requested")
        rows = score(keys)
        method = "model"
    except Unsupported:
        method = "reference"

        def collect(pair):
            i, k = pair
            row = simulate(k, reference_n, seed + i)
            if row["n"] != reference_n or row["seed"] != seed + i:
                raise ValueError("Reference sample mismatch")
            return row

        with ThreadPoolExecutor(workers) as pool:
            rows = list(pool.map(collect, enumerate(keys)))
    scores = dict(zip(keys, rows, strict=True))
    for row in scores.values():
        if not (
            isfinite(row["dps"])
            and row["dps"] > 0
            and isfinite(row["se"])
            and row["se"] >= 0
            and type(row["n"]) is int
            and (
                (
                    method == "model"
                    and row.get("analytic") is True
                    and row["n"] == 0
                    and row["se"] == 0
                    and "seed" not in row
                )
                or ("analytic" not in row and row["n"] >= 2)
            )
        ):
            raise ValueError("Invalid candidate estimate")
    shortlist = sorted(
        (k for k in keys if baseline is None or k != baseline),
        key=lambda k: -scores[k]["dps"],
    )[:5]
    return method, scores, shortlist
