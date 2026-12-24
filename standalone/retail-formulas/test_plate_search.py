"""Validate cache boundaries without launching SimC."""

import csv
import json
from pathlib import Path
from unittest import TestCase
from plate_search import CONTROL, EQUIPPED, PROFILE, encode
from ring_batch import lines, read_armor, RANKS


class PlateInputs(TestCase):
    def test_cartesian_inputs(self):
        for grid, size in ((CONTROL, 192), (EQUIPPED, 216)):
            items = json.loads(grid.cache_path.read_text())["items"]
            self.assertEqual(len(set(grid.rows)), size)
            pairs = set()
            for i, row in enumerate(grid.rows):
                fields = encode(items, i, grid).split()
                self.assertEqual(len(fields), 24 if grid.effects else 22)
                if grid.effects:
                    levels = tuple(map(int, fields[-2:]))
                    self.assertEqual(
                        levels,
                        (
                            285 if row[1] == 237834 else 0,
                            289 if row[2] == 151332 else 0,
                        ),
                    )
                    pairs.add(levels)
            if grid.effects:
                self.assertEqual(len(pairs), 4)

    def test_corrupted_cache(self):
        items = json.loads(EQUIPPED.cache_path.read_text())["items"]
        for slot, key, value in [
            ("237834", "effect_level", 0),
            ("151332", "effect_level", 288),
            ("258575", "id", 249370),
        ]:
            bad = {**items, slot: {**items[slot], key: value}}
            with self.assertRaises(ValueError):
                encode(bad, 0, EQUIPPED)

    def test_profile_and_gear_have_to_agree(self):
        with Path("tests/equipped_items.csv").open() as f:
            rows = list(csv.DictReader(f))
        profile = PROFILE.read_text().splitlines()
        for bad in [
            rows[1:],
            rows + [rows[0]],
            [{**rows[0], "effects": "1"}, *rows[1:]],
        ]:
            with self.assertRaises(ValueError):
                read_armor(bad, profile)
        # A new embellishment must not silently reuse the same item ID.
        wrist = next(r for r in rows if r["slot"] == "wrists")
        wrist["encoded"] = wrist["encoded"].replace("12384", "12385")
        with self.assertRaises(ValueError):
            read_armor(rows, [s.replace("12384", "12385") for s in profile])

    def test_ring_batch_preserves_sockets_and_other_gear(self):
        cases = [s.split() for s in lines()]
        self.assertEqual([tuple(map(int, row[-2:])) for row in cases], list(RANKS))
        for row in cases:
            self.assertEqual(row[:-2], cases[0][:-2])
            self.assertEqual(list(map(float, row[:4])), [617, 1065, 904, 56])
