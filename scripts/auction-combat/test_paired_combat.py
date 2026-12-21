import json
import unittest

from paired_combat import compare, forever_cases, summary


class CombatTest(unittest.TestCase):
    def test_thresholds(self):
        for wins in range(6):
            for seconds in (94, 95, 96):
                result = summary([100]*5, [seconds]*wins + [110]*(5-wins))
                self.assertEqual(result["passed"], wins >= 4 and seconds <= 95)
        for timings in ([1]*4, [1]*6, [1]*4+[0], [1]*4+[float("nan")]):
            with self.assertRaises(ValueError):
                summary([1]*5, timings)

    def test_alternation(self):
        calls = []

        def run(build):
            calls.append(build)
            return 1, [1, 2]

        self.assertFalse(compare(run, "a", "b")["passed"])
        self.assertEqual("".join(calls), "abbaabbaab")

    def test_sequence_and_drift(self):
        for index in range(1, 10):
            data = iter([[2, 1] if i == index else [1, 2] for i in range(10)])
            with self.assertRaises(ValueError):
                compare(lambda _: (1, next(data)), "a", "b")

    def test_grid(self):
        cases = list(forever_cases())
        self.assertEqual(len(cases), 12)
        grid = set()
        for name, count, body in cases:
            req = json.loads(body)
            opts = req["simOptions"]
            self.assertEqual(count, opts["iterations"])
            self.assertTrue(opts["useLabeledRands"])
            grid.add((name, int(opts["randomSeed"]), len(req["encounter"]["targets"])))
        self.assertEqual(grid, {(spec, seed, targets)
                                for spec in ("warrior-fury", "mage-fire")
                                for seed in range(3241701, 3241704)
                                for targets in (1, 3)})
