"""Experimental fixed-size common-seed blocks for top-five SimC verification."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from functools import lru_cache
from math import atan, comb, cos, pi, sin, sqrt
from statistics import mean, stdev
from time import perf_counter

from .final import Sample


@lru_cache(maxsize=256)
def critical(df, comparisons):
    """Two-sided 1% family error, Bonferroni over all pairs and looks."""

    # With t = sqrt(df) tan(theta), the density is proportional to
    # cos(theta) ** (df - 1). Integrate by parts for integer df.
    def integral(theta):
        s, c = sin(theta), cos(theta)
        power = df - 1
        value = s if power % 2 else theta
        for n in range(2 + power % 2, power + 1, 2):
            value = (s * c ** (n - 1) + (n - 1) * value) / n
        return value

    target = integral(pi / 2) * (1 - 0.01 / comparisons)
    lo, hi = 0.0, 1.0
    while integral(atan(hi / sqrt(df))) < target:
        hi *= 2
    for _ in range(55):
        mid = (lo + hi) / 2
        if integral(atan(mid / sqrt(df))) < target:
            lo = mid
        else:
            hi = mid
    return hi


def verify(shortlist, simulate, budgets, seed_base, block, *, workers=5):
    return _run(
        shortlist,
        simulate,
        budgets,
        seed_base,
        block,
        Sample.from_simc,
        workers=workers,
    )


def _run(shortlist, simulate, budgets, seed_base, block, decode, *, workers=5):
    if type(workers) is not int or workers < 1:
        raise ValueError("Invalid paired worker count")
    start = perf_counter()
    keys = list(shortlist)
    if not 1 <= len(keys) <= 5 or len(keys) != len(set(keys)):
        raise ValueError("Invalid shortlist")
    if (
        type(seed_base) is not int
        or seed_base <= 0
        or type(block) is not int
        or block < 2
    ):
        raise ValueError("Invalid paired seed or block")
    if (
        not budgets
        or any(
            type(n) is not int or n % block or n <= prev
            for prev, n in zip((0, *budgets), budgets)
        )
        or budgets[0] < 8 * block
    ):
        raise ValueError(
            "Require increasing whole blocks and at least eight at first look"
        )
    active = keys[:]
    history = {k: [] for k in keys}
    totals = {}
    rounds = []
    previous = 0
    comparisons = max(1, comb(len(keys), 2)) * len(budgets)

    def collect(job):
        key, seed = job
        row = simulate(key, block, seed) if stage is None else stage[job]
        if row["n"] != block or row["seed"] != seed:
            raise ValueError("Mismatched paired sample")
        return decode(row["n"], row["dps"], row["se"])

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for limit in budgets:
            count = limit // block
            jobs = [(k, seed_base + i) for i in range(previous, count) for k in active]
            # A simulator with per-fight output can supply many aligned
            # blocks per process. The replay still uses individual records.
            stage = None
            if callable(getattr(simulate, "paired_batches", None)):
                stage = simulate.paired_batches(
                    active, block, seed_base + previous, count - previous, pool
                )
                if set(stage) != set(jobs):
                    raise ValueError("Incomplete paired batches")
            batches = []
            for (key, seed), x in zip(jobs, pool.map(collect, jobs), strict=True):
                history[key].append(x.dps)
                totals[key] = totals[key].merge(x) if key in totals else x
                batches.append(dict(key=key, seed=seed, **asdict(x)))
            leader = max(active, key=lambda k: totals[k].dps)
            t = critical(count - 1, comparisons)
            remaining = [leader]
            tests = []
            for k in active:
                if k == leader:
                    continue
                gaps = [a - b for a, b in zip(history[leader], history[k], strict=True)]
                gap = mean(gaps)
                se = stdev(gaps) / sqrt(count)
                tests.append(dict(key=k, gap=gap, se=se))
                # Identical blocks do not establish precision.
                if se == 0 or gap <= t * se:
                    remaining.append(k)
            active = [k for k in active if k in remaining]
            rounds.append(
                dict(
                    limit=limit,
                    leader=leader,
                    remaining=active,
                    batches=batches,
                    critical=t,
                    tests=tests,
                )
            )
            if len(active) == 1:
                break
            previous = count
    return dict(
        paired_block=block,
        shortlist=keys,
        winner=leader,
        resolved=len(active) == 1,
        remaining=active,
        rounds=rounds,
        scores={k: asdict(s) for k, s in totals.items()},
        fights=sum(s.n for s in totals.values()),
        seconds=perf_counter() - start,
    )
