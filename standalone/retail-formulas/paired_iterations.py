"""Pack SimC blocks into fewer processes and align compatible candidates."""

from math import isclose, sqrt
from random import Random
from statistics import mean, pstdev
import marks_search as m


class Aligned:
    def __init__(self, sim, build, rows, bows):
        self.sim, self.build, self.rows, self.bows = sim, build, rows, bows
        self.seen = set()
        self.jobs = []

    def _run(self, job):
        seed, n, k, block = job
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

    def paired_batches(self, keys, block, first, count, pool):
        if len({self.rows[k][2] for k in keys}) != 1:
            raise ValueError("Different haste")
        # SimC checks for duplicate seeds linearly on every iteration.
        # Cap process size to keep that cost bounded.
        step = max(1, 2000 // block)
        chunks = [(first + i, min(step, count - i)) for i in range(0, count, step)]
        jobs = [(seed, n, k, block) for seed, n in chunks for k in keys]

        data = dict(zip(jobs, pool.map(self._run, jobs), strict=True))
        result = {}
        for seed, n in chunks:
            group = {k: data[seed, n, k, block] for k in keys}
            self.jobs.append(dict(seed=seed, blocks=n, keys=list(keys)))
            result.update(self._partition(group, block, seed, seed))
        return result

    def _partition(self, group, block, seed, logical):
        ids = sorted(next(iter(group.values())))
        if any(
            values.keys() != group[next(iter(group))].keys()
            for values in group.values()
        ):
            raise ValueError("Divergent SimC iteration seeds")
        if self.seen.intersection(ids):
            raise ValueError("Repeated iteration")
        self.seen.update(ids)
        # SimC returns damage-sorted halves. Partition by a common
        # shuffled ordering of IDs, never by position in those halves.
        Random(seed).shuffle(ids)
        result = {}
        for k, values in group.items():
            for i in range(len(ids) // block):
                sample = [values[j] for j in ids[i * block : (i + 1) * block]]
                result[k, logical + i] = dict(
                    seed=logical + i,
                    n=block,
                    dps=mean(sample),
                    se=pstdev(sample) / sqrt(block),
                )
        return result


class ByHaste(Aligned):
    """Use one independent seed stream per haste group and backup per key."""

    def __init__(self, sim, build, rows, bows, shortlist, max_blocks):
        super().__init__(sim, build, rows, bows)
        self.keys = list(shortlist)
        self.stride = max_blocks

    def group_key(self, k):
        return self.rows[k][2]

    def plan(self, keys, block, first, count):
        groups = {}
        for k in keys:
            groups.setdefault(self.group_key(k), []).append(k)
        step = max(1, 2000 // block)
        for i in range(0, count, step):
            for group in groups.values():
                # Keep the same stream when the first group member drops out.
                idx = next(
                    j
                    for j, k in enumerate(self.keys)
                    if self.group_key(k) == self.group_key(group[0])
                )
                yield dict(
                    first=first + i,
                    seed=first + i + self.stride * idx,
                    blocks=min(step, count - i),
                    keys=group,
                )

    def backup(self, job):
        return [
            job["first"] + self.stride * (len(self.keys) + self.keys.index(k))
            for k in job["keys"]
        ]

    def paired_batches(self, keys, block, first, count, pool):
        chunks = list(self.plan(keys, block, first, count))
        work = [(j["seed"], j["blocks"], k, block) for j in chunks for k in j["keys"]]
        samples = dict(zip(work, pool.map(self._run, work), strict=True))
        result = {}
        for j in chunks:
            group = {k: samples[j["seed"], j["blocks"], k, block] for k in j["keys"]}
            ids = next(iter(group.values())).keys()
            if all(v.keys() == ids for v in group.values()):
                result.update(self._partition(group, block, j["seed"], j["first"]))
            else:
                # Do not keep a common subset: mismatches may depend on the fight.
                j["retry"] = self.backup(j)
                retries = [
                    (s, j["blocks"], k, block)
                    for s, k in zip(j["retry"], j["keys"], strict=True)
                ]
                for (s, _, k, _), values in zip(
                    retries, pool.map(self._run, retries), strict=True
                ):
                    result.update(self._partition({k: values}, block, s, j["first"]))
            self.jobs.append(j)
        return result


class ByHasteCrit(ByHaste):
    """Separate crit-driven proc streams before sampling any fights."""

    def group_key(self, k):
        return self.rows[k][2], self.rows[k][1]
