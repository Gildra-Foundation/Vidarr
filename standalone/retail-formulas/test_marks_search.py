import unittest
from unittest.mock import patch
import marks_search as m
from marks_batch import profile, SENTINEL


class MarksSearch(unittest.TestCase):
    def test_native_builds(self):
        for build in SENTINEL:
            args = profile(build)
            self.assertFalse(any(x.startswith("actions") for x in args))
            self.assertIn("hero_talents=sentinel:1", args)
            self.assertEqual(
                any("critical_precision:1" in x for x in args), build == "critical"
            )
        with self.assertRaises(ValueError):
            profile("unknown")

    def test_disjoint_grids_and_seeds(self):
        seen = set()
        for build in [None, *SENTINEL]:
            rows = m.grid(build)
            self.assertEqual(len(set(rows)), 192 if build else 96)
            self.assertTrue(all(sum(row[1:]) == 2400 for row in rows))
            if build:
                self.assertTrue(set(rows).isdisjoint(m.grid(None)))
            for mode in m.SEEDS:
                start = m.seed_for(mode, build)
                seeds = range(start, start + len(rows) + 5 * len(m.LIMITS))
                self.assertTrue(seen.isdisjoint(seeds))
                seen.update(seeds)

    def test_only_static_inputs_reach_model(self):
        with patch.object(
            m.subprocess, "check_output", return_value="200\n100\n"
        ) as call:
            scores = m.predict([0, 1], "critical")
        self.assertEqual(call.call_args.args[0][1:], [SENTINEL["critical"]])
        self.assertEqual(
            call.call_args.kwargs["input"],
            "109 491 1120 630 460 190\n109 491 1120 630 190 460\n",
        )
        self.assertEqual([x["dps"] for x in scores], [200, 100])
