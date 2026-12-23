"""Verify every finalist, spending additional independent samples on close calls."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, asdict
from math import hypot, isfinite, sqrt, comb
from statistics import NormalDist
from time import perf_counter


@dataclass(frozen=True)
class Sample:
    n: int
    dps: float
    se: float

    def __post_init__(self):
        if (
            type(self.n) is not int
            or self.n < 2
            or not (
                isfinite(self.dps)
                and self.dps > 0
                and isfinite(self.se)
                and self.se > 0
            )
        ):
            raise ValueError("Invalid SimC sample")

    @classmethod
    def from_simc(cls, n, dps, se):
        # engine/util/sample_data.hpp divides the centered sum by n.
        if type(n) is not int or n < 2:
            raise ValueError("Invalid sample count")
        return cls(n, dps, se * sqrt(n / (n - 1)))

    def merge(self, other):
        n = self.n + other.n
        gap = other.dps - self.dps
        # Unbiased standard errors are converted back to centered sums.
        m2 = sum(x.se**2 * x.n * (x.n - 1) for x in (self, other))
        m2 += gap**2 * self.n * other.n / n
        return Sample(n, self.dps + gap * other.n / n, sqrt(m2 / (n * (n - 1))))


def verify(shortlist, simulate, budgets, seed_base):
    """simulate(key, n, seed) must return the actual n, seed, dps and se."""
    return _run(shortlist, simulate, budgets, seed_base, Sample.from_simc)


def _run(shortlist, simulate, budgets, seed_base, decode):
    start = perf_counter()
    keys = list(shortlist)
    if not 1 <= len(keys) <= 5 or len(set(keys)) != len(keys):
        raise ValueError("Expected one to five distinct finalists")
    if not budgets or any(
        type(b) is not int or b - a < 2 for a, b in zip((0, *budgets), budgets)
    ):
        raise ValueError("Invalid cumulative budgets")
    if type(seed_base) is not int or seed_base <= 0:
        raise ValueError("Invalid seed base")
    z = NormalDist().inv_cdf(1 - 0.01 / (2 * max(1, comb(len(keys), 2)) * len(budgets)))
    active = keys[:]
    totals = {}
    rounds = []
    previous = 0
    with ThreadPoolExecutor(max_workers=len(keys)) as pool:
        for index, limit in enumerate(budgets):
            n = limit - previous
            jobs = [(k, seed_base + 5 * index + keys.index(k)) for k in active]

            def collect(job):
                k, seed = job
                row = simulate(k, n, seed)
                if row["n"] != n or row["seed"] != seed:
                    raise ValueError("SimC count or seed mismatch")
                return decode(row["n"], row["dps"], row["se"])

            batches = dict(zip(active, pool.map(collect, jobs), strict=True))
            for k, x in batches.items():
                totals[k] = totals[k].merge(x) if k in totals else x
            leader = max(active, key=lambda k: totals[k].dps)
            best = totals[leader]
            active = [
                k
                for k in active
                if best.dps - totals[k].dps <= z * hypot(best.se, totals[k].se)
            ]
            rounds.append(
                dict(
                    limit=limit,
                    leader=leader,
                    remaining=active,
                    batches=[
                        dict(key=k, seed=seed, **asdict(batches[k])) for k, seed in jobs
                    ],
                )
            )
            if len(active) == 1:
                break
            previous = limit
    return dict(
        shortlist=keys,
        winner=leader,
        resolved=len(active) == 1,
        remaining=active,
        z=z,
        rounds=rounds,
        scores={k: asdict(s) for k, s in totals.items()},
        fights=sum(x.n for x in totals.values()),
        seconds=perf_counter() - start,
    )
