"""One real source mutation at a time in the offline analysis only."""

import csv
from math import isclose
from pathlib import Path
from random import Random
import sys
import types
from unittest import TestCase, TestLoader, TestResult

SRC = Path(__file__).with_name("analyze.py")
CASES = [
    ("width", "WIDTH = 3.2", "WIDTH = 2.0"),
    ("relative_to_leader", "/ base * 100", '/ leader["dps"] * 100'),
    ("runner_up", "max(bounds, key=lambda b: b.upper_pp)", "bounds[0]"),
    ("subset", "if rank == 1:", "if rank == 1 or not row['contender']:"),
    ("bad_se", "isfinite(error) and error >= 0", "isfinite(error)"),
    ("wrong_id", 'gap["index"] == leader["index"]', "True"),
    ("wrong_seed", 'stage["seed"] == seed', "True"),
    ("boundary", "if first.upper_pp >= tolerance", "if first.upper_pp > tolerance"),
    ("strict", "if final.upper_pp >= 0", "if final.upper_pp >= tolerance"),
    ("reused_winner", "final = last", "final = first"),
    ("count_twice", "primary + 4 * sizes", "primary + 8 * sizes"),
]


class Replay(TestCase):
    def generate(self):
        draws = Random(13933)
        for _ in range(256):
            ids = list(range(6))
            draws.shuffle(ids)
            damage = [1000 - i for i in sorted(draws.sample(range(900), 6))]
            base = damage[ids.index(0)]
            carts = {k: ([k, k], 2 * k) for k in ids}
            rows = []
            independent = []
            for pos, (idx, dps) in enumerate(zip(ids, damage)):
                error = draws.randrange(0, 200) if pos else 0
                delta = dps - damage[0]
                if pos:
                    independent.append((delta * 5 + 16 * error, idx))
                rows.append(
                    dict(
                        index=idx,
                        dps=dps,
                        lots=[idx, idx],
                        price=2 * idx,
                        contender=False,
                        gain_pct=100 * (dps / base - 1),
                        vs_leader=dict(index=ids[0], delta_dps=delta, se_dps=error),
                    )
                )
            maximum = max(independent, key=lambda p: p[0])
            stage = dict(
                seed=497,
                groups=32,
                ranking=rows,
                contrasts=dict(width_se=3.2, pair_count=15, unresolved=maximum[0] >= 0),
            )
            yield stage, carts, maximum[0] * 20 / base, maximum[1]

    def test_integer_oracle(self):
        for stage, carts, value, challenger in self.generate():
            result = module.evaluate(stage, 497, 32, carts)
            self.assertTrue(isclose(result.upper_pp, value, abs_tol=1e-10))
            self.assertEqual(result.challenger, challenger)

    def test_reject_invalid_inputs(self):
        for key, value in [
            ("index", 99),
            ("se_dps", -1),
            ("se_dps", float("inf")),
            ("delta_dps", 42),
        ]:
            # Mutate a challenger that cannot supply the maximum after removing its error.
            stage, carts, *_ = next(self.generate())
            self.assertRaises(ValueError, module.evaluate, stage, 499, 32, carts)
            stage["ranking"][-1]["vs_leader"][key] = value
            self.assertRaises(ValueError, module.evaluate, stage, 497, 32, carts)

    def test_exact_bound(self):
        a = module.Bound(32, 1000.0, 1, 2, 2, -1.0, 2.0, 0.01)
        b = module.Bound(128, 1000.0, 2, 1, 2, -1.0, 2.0, 0.003)
        rows = list(
            module.scenario(
                "example",
                "test",
                {0: {"refined": {}}},
                {0: (a, b)},
                {},
                {("test", 0): frozenset(range(6))},
                [],
            )
        )
        self.assertEqual(
            [x["threshold_pp"] for x in rows], [0, 0.01, 0.02, 0.05, 0.1, 0.2]
        )
        self.assertEqual([x["changed"] for x in rows], [0, 0, 1, 1, 1, 1])
        self.assertEqual([x["fixed6_with_first"] for x in rows], [30, 30, 6, 6, 6, 6])
        self.assertEqual([x["open_at_threshold"] for x in rows], [1, 0, 0, 0, 0, 0])
        self.assertEqual([x["open_at_zero"] for x in rows], [1] * 6)


if __name__ == "__main__":
    text = SRC.read_text()
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow("mutation status tests failed".split())
    survivors = []
    for label, old, new in [("baseline", "", ""), *CASES, ("restored", "", "")]:
        if old and text.count(old) != 1:
            raise ValueError(old)
        source = text.replace(old, new) if old else text
        module = types.ModuleType("offline")
        module.__file__ = str(SRC)
        sys.modules["offline"] = module
        exec(compile(source, str(SRC), "exec"), module.__dict__)
        result = TestResult()
        TestLoader().loadTestsFromTestCase(Replay).run(result)
        failed = sorted(
            t.id().split(".")[-1] for t, _ in result.errors + result.failures
        )
        if result.testsRun != 3 or not old and failed:
            raise ValueError((label, result.errors, result.failures))
        if old and not failed:
            survivors.append(label)
        out.writerow(
            [
                label,
                ("killed" if failed else "survived") if old else "clean",
                result.testsRun,
                " ".join(failed),
            ]
        )
    if survivors:
        raise ValueError(survivors)
