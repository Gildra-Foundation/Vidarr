import unittest
from contextlib import redirect_stdout
from io import StringIO

from gear_report import compare


class GearReportTest(unittest.TestCase):
    def test_gain_uses_each_engines_base_and_includes_downgrade(self):
        def sample(simc, rust):
            return dict(simc=simc, rust=rust, simc_se=2, rust_se=1)

        rows = dict(base=sample(100, 200), up=sample(110, 220), down=sample(99, 210))
        with redirect_stdout(StringIO()):
            up, down = compare(rows, "test", "all")
        self.assertEqual(up["error_pp"], 0)
        self.assertEqual(up["delta_error"], 10)
        self.assertTrue(up["simc_clear"])
        self.assertAlmostEqual(up["delta_error_ci95"], 1.96 * 10**0.5)
        self.assertFalse(down["simc_clear"])
        self.assertFalse(down["same_direction"])
        self.assertEqual(down["simc_rank"], 3)
        self.assertEqual(down["rust_rank"], 2)


if __name__ == "__main__":
    unittest.main()
