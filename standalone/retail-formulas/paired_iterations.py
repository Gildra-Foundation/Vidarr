"""Pack equal-haste paired SimC blocks into fewer processes."""

from math import isclose, sqrt
from random import Random
from statistics import mean, pstdev
import marks_search as m


class Aligned:
    def __init__(self, sim, build, rows, bows):
        self.sim, self.build, self.rows, self.bows = sim, build, rows, bows
        self.seen = set()
        self.jobs = []

    def paired_batches(self, keys, block, first, count, pool):
        if len({self.rows[k][2] for k in keys}) != 1:
            raise ValueError("Different haste")
        # SimC checks for duplicate seeds linearly on every iteration.
        # Cap process size to keep that cost bounded.
        step = max(1, 2000 // block)
        chunks = [(first + i, min(step, count - i)) for i in range(0, count, step)]
        jobs = [(seed, n, k) for seed, n in chunks for k in keys]

        def run(job):
            seed, n, k = job
            level, *ratings = self.rows[k]
            row, values = m.marks_batch.sample(
                self.sim,
                level,
                ratings,
                seed,
                n * block,
                build=self.build,
                iterations=True,
            )
            if list(row[:9]) != [
                level,
                *self.bows[str(level)],
                *ratings,
                seed,
                n * block,
            ]:
                raise ValueError("Unexpected SimC input")
            if (
                len(values) != n * block
                or not isclose(mean(values.values()), row[-2], rel_tol=1e-10)
                or not isclose(
                    pstdev(values.values()) / sqrt(len(values)), row[-1], rel_tol=1e-8
                )
            ):
                raise ValueError("Incomplete iteration output")
            return values

        data = dict(zip(jobs, pool.map(run, jobs), strict=True))
        result = {}
        for seed, n in chunks:
            ids = sorted(data[seed, n, keys[0]])
            if self.seen.intersection(ids):
                raise ValueError("Repeated iteration")
            self.seen.update(ids)
            # SimC returns damage-sorted halves. Partition by a common
            # shuffled ordering of IDs, never by position in those halves.
            Random(seed).shuffle(ids)
            self.jobs.append(dict(seed=seed, blocks=n, keys=list(keys)))
            for k in keys:
                values = data[seed, n, k]
                if values.keys() != data[seed, n, keys[0]].keys():
                    raise ValueError("Divergent SimC iteration seeds")
                for i in range(n):
                    group = [values[j] for j in ids[i * block : (i + 1) * block]]
                    result[k, seed + i] = dict(
                        seed=seed + i,
                        n=block,
                        dps=mean(group),
                        se=pstdev(group) / sqrt(block),
                    )
        return result
