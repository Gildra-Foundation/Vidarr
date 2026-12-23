"""Regression checks independent of SimC and its data files."""

import json
from pathlib import Path
import tempfile
import unittest

from offline import load, resolve, arguments
from trials import cases


class OfflineTests(unittest.TestCase):
    def test_loadouts(self):
        cache = load()
        saved = json.loads(Path("inputs/stats.json").read_text())
        count = 0
        for key, data in cases():
            if key.startswith(("Elkardia-", "MID1-", "MID2-")):
                tree, stats, _ = resolve(cache, data)
                self.assertEqual(stats, saved[key], key)
                self.assertEqual(tree, "slayer" if key.startswith("MID") else "thane")
                count += 1
        self.assertEqual(count, 24)

    def test_base_arguments(self):
        profiles = dict(cases())
        for row in json.loads(Path("linked_actions.json").read_text()):
            data = profiles[row["profile"] + "-base"]
            build = resolve(load(), data)
            self.assertEqual(arguments(build)[:13], row["inputs"][:13])
            old = {
                int(k): float(v) for k, v in (a.split("=") for a in row["inputs"][13:])
            }
            changed = {1245054, 1251822, 1307906, 1317582, 13079062, 13175822}
            for k in (old.keys() | build[2].keys()) - changed:
                self.assertEqual(old[k], build[2][k])

    def test_equipment_ratings(self):
        # Integer stat changes in the 18428cd debug trace.
        profiles = dict(cases())
        first = resolve(load(), profiles["MID1-base"])[2]
        self.assertAlmostEqual(first[1245054], 85, places=3)
        self.assertEqual(int(first[1251822]), 757)
        second = resolve(load(), profiles["MID2-base"])[2]
        for k, rating in [
            (1307906, 377),
            (13079062, -62),
            (1317582, 433),
            (13175822, -73),
        ]:
            self.assertEqual(int(second[k]), rating)

    def test_unknown_gear(self):
        with self.assertRaisesRegex(ValueError, "Unknown loadout"):
            resolve(
                load(), Path("hero.simc").read_text().replace("id=251241", "id=999999")
            )

    def test_incompatible(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "old.json"
            for field in ("simc", "schema"):
                path.write_text(json.dumps({**load(), field: "old"}))
                with self.assertRaisesRegex(ValueError, "Incompatible"):
                    load(path)


if __name__ == "__main__":
    unittest.main()
