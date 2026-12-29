import csv
import unittest

from verify_market import REPORTS, SUITES, campaign


class Evidence(unittest.TestCase):
    def test_require_every_test_and_an_actual_failure(self):
        for suite, spec in SUITES.items():
            with (REPORTS / suite / "mutations.csv").open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(campaign(rows, *spec), spec[0])
            for index in range(1, len(rows) - 1):
                for key, value in [("failed", ""), ("exit", "1"), ("tests", "0")]:
                    broken = rows.copy()
                    broken[index] = {**rows[index], key: value}
                    with self.subTest(
                        suite=suite, index=index, key=key
                    ), self.assertRaises(ValueError):
                        campaign(broken, *spec)
            for broken in (
                rows[1:],
                rows[:-1],
                [*rows[:-2], rows[-3], rows[-1]],
                rows[::-1],
            ):
                with self.assertRaises(ValueError):
                    campaign(broken, *spec)


if __name__ == "__main__":
    unittest.main()
