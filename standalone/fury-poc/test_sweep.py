import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from offline import load, resolve, arguments
from sweep import grid
from sweep_report import evaluate
from trials import cases


class SweepTests(unittest.TestCase):
    def test_grid(self):
        cache = load(Path("inputs/sweep-cache.json"))
        inputs = set()
        data = dict(grid())
        for profile in ("Elkardia", "MID1", "MID2"):
            keys = [k for k in data if k.startswith(profile + "-")]
            self.assertEqual(len(keys), 117)
            self.assertEqual(keys[0], profile + "-base-base")
        for d in data.values():
            inputs.add(tuple(arguments(resolve(cache, d))))
        self.assertEqual(len(inputs), 351)
        old = dict(cases())
        for ident, case in [(249671, "spine"), (251117, "whirl")]:
            key = "MID2-base-" + str(ident) + "_344"
            self.assertEqual(data[key], old["MID2-" + case])
            _, _, effects = resolve(cache, data[key])
            _, _, enchanted = resolve(cache, data[key + "_ench"])
            self.assertNotIn(1291718, effects)
            self.assertAlmostEqual(enchanted[1297652], 2 * effects[1297652])

    def test_delta(self):
        def sample(x):
            return dict(dps=x, se=1)

        with redirect_stdout(StringIO()):
            (row,) = evaluate(
                ["a", "b"],
                dict(a=sample(100), b=sample(110)),
                dict(a=sample(200), b=sample(219)),
            )
        self.assertAlmostEqual(row["error_pp"], -0.5)
        self.assertTrue(row["same"] and row["clear"])
        self.assertEqual(row["rust_rank"], 1)
