import csv
import json
from pathlib import Path
import unittest

from caster_chain import state
from caster_compare import compare
from caster_fights import SEEDS


class ChainTests(unittest.TestCase):
    def test_decision_keys_separate_procs_and_resource(self):
        for spec, proc in [
            (63, "hot_streak"),
            (64, "fingers_of_frost"),
            (258, "void_volley"),
            (265, "nightfall"),
            (266, "demonic_core"),
        ]:

            def key(buffs, resources):
                return state(spec, (0, "spell", resources, buffs))

            self.assertNotEqual(key({}, {}), key({proc: 1}, {}))
            self.assertNotEqual(key({proc: 1}, {}), key({proc: 2}, {}))
        self.assertNotEqual(
            state(258, (0, "a", {"insanity": 0}, {})),
            state(258, (0, "a", {"insanity": 50}, {})),
        )
        self.assertNotEqual(
            state(266, (0, "a", {"soul_shard": 0}, {})),
            state(266, (0, "a", {"soul_shard": 3}, {})),
        )

    def test_bind_by_build_not_row_order(self):
        path = Path(__file__).parent / "tests/caster_fights"
        rows = list(
            csv.DictReader((path / "h23.tsv").read_text().splitlines(), delimiter="\t")
        )
        refs = json.loads((path / "confirm.json").read_text())

        def check(actual, reference):
            return list(compare(actual, reference, SEEDS["confirm"]))

        self.assertEqual(check(rows, refs), check(rows[::-1], refs[::-1]))
        self.assertAlmostEqual(check(rows, refs)[0][3], -0.7969, places=4)
        for bad in [
            rows[:-1],
            rows + [rows[0]],
            [{**rows[0], "profile": "other"}] + rows[1:],
        ]:
            with self.assertRaises(ValueError):
                check(bad, refs)
        for bad in [refs[:-1], refs + [refs[0]], [{**refs[0], "seed": 0}] + refs[1:]]:
            with self.assertRaises(ValueError):
                check(rows, bad)
