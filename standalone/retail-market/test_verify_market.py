import csv
import unittest
from unittest.mock import patch

from verify_market import COLD, REPORTS, campaign, campaigns, measurements, python


class Evidence(unittest.TestCase):
    def test_require_every_test_and_an_actual_failure(self):
        total = 0
        for suite, path, spec in campaigns():
            with path.open() as stream:
                rows = list(csv.DictReader(stream))
            detected = campaign(rows, *spec)
            self.assertEqual(detected, spec[0])
            total += detected
            corrupt = [
                ("failed", ""),
                ("failed", " , "),
                ("failed", "repeated,repeated"),
                ("failed", " ".join(f"test{i}" for i in range(spec[1] + 1))),
                ("exit", "1"),
                ("tests", "0"),
            ]
            if "status" in rows[0]:
                corrupt.append(("status", "survived"))
            for index in range(1, len(rows) - 1):
                for key, value in corrupt:
                    broken = rows.copy()
                    broken[index] = {**rows[index], key: value}
                    with self.subTest(
                        suite=suite, index=index, key=key, value=value
                    ), self.assertRaises(ValueError):
                        campaign(broken, *spec)
            for broken in (
                rows[1:],
                rows[:-1],
                [*rows[:-2], rows[-3], rows[-1]],
                rows[::-1],
                [{**rows[0], "failed": "test"}, *rows[1:]],
                [*rows[:-1], {**rows[-1], "exit": "101"}],
            ):
                with self.assertRaises(ValueError):
                    campaign(broken, *spec)
        self.assertEqual(total, 151)

    def test_each_archived_summary_requires_an_exact_read_only_reproduction(self):
        level = REPORTS / "level-market"
        builds = REPORTS / "market-builds"
        commands = [
            (COLD / "check.py",),
            (COLD / "check.py", level),
            (level / "compare.py",),
            (builds / "benchmark.py",),
        ]
        # Execute each audit once, then corrupt its output in memory.
        outputs = {cmd: python(*cmd) for cmd in commands}
        with patch(
            "verify_market.python", side_effect=lambda *cmd: outputs[cmd]
        ) as run:
            measurements()
            self.assertCountEqual([c.args for c in run.call_args_list], commands)
            for cmd, output in outputs.items():
                with self.subTest(command=cmd), self.assertRaises(ValueError):
                    outputs[cmd] = output + b"\n"
                    measurements()
                outputs[cmd] = output


if __name__ == "__main__":
    unittest.main()
