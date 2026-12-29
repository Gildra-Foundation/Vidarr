"""Exercise integer thresholds, set reuse, rejected evidence and real mutations."""

import csv
from copy import deepcopy
from itertools import product
from math import inf, nextafter, sqrt
from pathlib import Path
from random import Random
import sys
import types
from unittest import TestCase, TestLoader, TestResult

SRC = Path(__file__).with_name("replay.py")


class Costs(TestCase):
    def test_strict_boundary_and_zero(self):
        for k in (2, 3):
            cutoff = 3.2 / sqrt(k)
            self.assertEqual(M.length(cutoff, (k, 4), 3.2), 4)
            self.assertEqual(M.length(nextafter(cutoff, inf), (k, 4), 3.2), k)
        self.assertEqual(M.length(M.standard(0, 0), (2, 4), 3.2), 4)
        self.assertEqual(M.standard(1, 0), inf)
        for args in [(-1, 1), (1, -1), (inf, 0), (1, inf), (float("nan"), 1)]:
            with self.assertRaises(ValueError):
                M.standard(*args)

    def test_generated_contrasts(self):
        g = Random(6217)
        keys = {i: i + 10 for i in range(6)}
        for _ in range(512):
            ids = g.sample(range(6), 6)
            pilot = [dict(index=ids[0])]
            points = {keys[0], keys[ids[0]], keys[ids[2]]}
            ratios = []
            for idx, gap in zip(ids[1:], sorted(g.sample(range(1, 1500), 5))):
                error = g.randrange(1, 600)
                ratios.append((gap, error))
                pilot.append(
                    dict(
                        index=idx,
                        vs_leader=dict(index=ids[0], delta_dps=-gap, se_dps=error),
                    )
                )
                if gap * 5 <= 16 * error:
                    points.add(keys[idx])
            r, _ = M.extract(dict(ranking=pilot), keys, 0, ids[2])
            self.assertEqual(points, r.close)
            self.assertEqual(r.vectors, frozenset(keys.values()))
            for choices in [(2, 4), (2, 3, 4)]:
                oracle = next(
                    (
                        k
                        for k in choices
                        if all(25 * x * x * k > 256 * y * y for x, y in ratios)
                    ),
                    4,
                )
                self.assertEqual(M.length(r.z, choices, 3.2), oracle)

    def test_promotions_match_independent_masks(self):
        g = Random(126638)
        for _ in range(144):
            requests = []
            levels = []
            for _ in range(g.randint(1, 6)):
                vectors = [0, *g.sample(range(1, 14), 5)]
                k = g.choice([2, 3, 4])
                levels.append(k)
                requests.append(
                    M.Request(
                        1,
                        frozenset(vectors),
                        frozenset(vectors[:3]),
                        {2: 3.0, 3: 2.0, 4: 1.0}[k],
                    )
                )
            v = M.costs(requests, (2, 3, 4), 3.2)

            def oracle(levels):
                pairs = {(x, k) for r, k in zip(requests, levels) for x in r.vectors}
                return sum(k for _, k in pairs), len(set(levels))

            def prefix(field):
                return len(
                    {
                        (x, g)
                        for r, k in zip(requests, levels)
                        for x in getattr(r, field)
                        for g in range(k)
                    }
                )

            self.assertEqual((v["split"], v["blocks"]), oracle(levels))
            self.assertEqual(v["prefix"], prefix("vectors"))
            self.assertEqual(v["restricted"], prefix("close"))
            self.assertEqual(v["common"], oracle([max(levels)] * len(levels))[0])
            self.assertEqual(
                [v["n2"], v["n3"], v["n4"]], [levels.count(k) for k in [2, 3, 4]]
            )
            choices = (tuple(range(k, 5)) for k in levels)
            best = min(oracle(c) for c in product(*choices))
            self.assertEqual((v["promoted"], v["promoted_blocks"]), best)

    def test_observed_trigger(self):
        keys = M.indexed_keys()
        samples = list(M.inputs())
        for s in samples:
            active, results = M.validate(*s, keys)
            if s[0] == "sync-equipped":
                self.assertEqual(len(active), 21)
                self.assertEqual(sum(r["k24"] == 2 for r in results), 11)
                self.assertEqual(sum(r["limiting_rank"] > 2 for r in results), 4)
                self.assertEqual(sum(r["unresolved4"] for r in results), 6)
                _, summary = M.prices(s[0], s[2], active, 4096)
                v = next(x for x in summary if x["policy"] == "2-4")
                self.assertEqual(v["primary"], 121)
                self.assertEqual(v["split_work"], 1183744)
                self.assertEqual(v["prefix_work"], 1150976)
                self.assertEqual(v["local_pair_units"], 930)
                self.assertEqual(v["prefix"], 160)

    def test_history_rejected(self):
        keys = M.indexed_keys()
        s = next(x for x in M.inputs() if x[0] == "sync-equipped")
        for field in ("job", "leader", "groups", "lot", "omit", "seed", "copy"):
            clone = deepcopy(s)
            first = clone[1][0]
            if field == "leader":
                first["summary"]["leader"] = -1
            if field == "groups":
                first["refined"]["groups"] -= 1
            if field == "omit":
                del first["refined"]
            if field == "seed":
                first["refined"]["seed"] = first["checked"]["seed"]
            if field == "copy":
                first["frozen"]["seed"] += 1
            if field == "lot":
                idx = first["frozen"]["predictions"][0]["index"]
                first["frozen"]["predictions"][0]["lots"] = [1, 1]
                for step in ("checked", "refined"):
                    next(x for x in first[step]["ranking"] if x["index"] == idx)[
                        "lots"
                    ] = [1, 1]
            if field == "job":
                clone[-1][0] = 1
            with self.assertRaises((ValueError, KeyError)):
                M.validate(*clone, keys)

    def test_jobs_and_limits(self):
        a, b = [M.Request(i, frozenset((0, 1)), frozenset((0, 1)), 1.0) for i in (0, 1)]
        for rs in [
            [a, b],
            [a] * 33,
            [M.Request(1, frozenset(range(34)), frozenset((0, 1)), 1.0)],
        ]:
            with self.assertRaises(ValueError):
                M.costs(rs, (2, 4), 3.2)
        r = dict(
            verification_batches=[], refinement_batches=[dict(jobs=[0], candidates=3)]
        )
        with self.assertRaises(ValueError):
            M.prices("budget", r, {0: a}, 4096)
        with self.assertRaises(ValueError):
            M.prices("budget", r, {0: a, 1: b}, 4096)
        r["refinement_batches"].append(dict(jobs=[1], candidates=1))
        with self.assertRaises(ValueError):
            M.prices("budget", r, {0: a, 1: b}, 4096)


CHANGES = [
    ("boundary", "if z > target / sqrt(k):", "if z >= target / sqrt(k):"),
    ("linear", "target / sqrt(k)", "target / k"),
    ("tie", "return 0.0", "return inf"),
    ("negative", "se >= 0", "True"),
    ("all", "weakest = min(scored)", "weakest = max(scored)"),
    ("first", "weakest = min(scored)", "weakest = scored[0]"),
    ("skip_pick", "keys[pick], ", ""),
    ("width", "WIDTH = 3.2", "WIDTH = 2.0"),
    ("union", "setdefault(k, set())", "setdefault(4, set())"),
    ("prefix", "sum(max(k for", "sum(min(k for"),
    ("drop_all", "if v in r.close", "if v in r.vectors"),
    ("unbounded", "if v >= k", "if v >= 2"),
    ("separate", '== 1, "mixed actor"', '<= 2, "mixed actor"'),
    ("bad_reuse", '== b["candidates"]', ">= 1"),
    ("history", 'r["summary"]["leader"] == leader', "True"),
    ("seed", "advance(seed, first_n)", "seed"),
    (
        "omit_precheck",
        'initial = sum(b["candidates"]',
        'initial = sum(0*b["candidates"]',
    ),
]


def campaign():
    global M
    original = SRC.read_text()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["mutation", "status", "tests", "failed"])
    edits = [("baseline", "", ""), *CHANGES, ("restored", "", "")]
    for name, before, after in edits:
        if before and original.count(before) != 1:
            raise ValueError((name, original.count(before)))
        source = original.replace(before, after) if before else original
        M = types.ModuleType("cost_candidate")
        M.__file__ = str(SRC)
        sys.modules[M.__name__] = M
        exec(compile(source, str(SRC), "exec"), M.__dict__)
        result = TestResult()
        TestLoader().loadTestsFromTestCase(Costs).run(result)
        failed = " ".join(
            sorted(x._testMethodName for x, _ in result.errors + result.failures)
        )
        writer.writerow(
            [name, "killed" if failed else "clean", result.testsRun, failed]
        )
        if bool(before) != bool(failed) or result.testsRun != 6:
            raise ValueError((name, result.errors, result.failures))


if __name__ == "__main__":
    campaign()
