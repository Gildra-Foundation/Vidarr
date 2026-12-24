"""Static inputs must distinguish hand order and reject unmodeled item effects."""

import csv
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch
import json
import weapon_batch as batch


class WeaponInputs(TestCase):
    def test_orders(self):
        for full in (False, True):
            rows = [row.split() for row in batch.lines(range(32), full)]
            self.assertEqual(len(set(map(tuple, rows))), 32)
            for i, (a, b, swap) in enumerate(batch.ROWS):
                row = rows[i]
                self.assertEqual(len(row), 33 if full else 29)
                self.assertEqual(
                    list(map(int, row[24:29])),
                    [7967, 7967, *([b, a] if swap else [a, b]), 1245054],
                )
                self.assertEqual(float(row[4]), 119 if swap else 124)
                self.assertEqual(float(row[12]), 1122 if full else 1004)
                self.assertEqual(float(row[2]), 1034 if full else 917)
                if full:
                    self.assertEqual(
                        list(map(int, row[29:])), [249343, 289, 249342, 289]
                    )

    def test_weapon_effect_identity(self):
        data = json.loads(batch.CACHE.read_text())
        data["hands"]["off_hand"]["encoded"] = data["hands"]["off_hand"][
            "encoded"
        ].replace("/12693", "")
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "test.json"
            path.write_text(json.dumps(data))
            with patch.object(batch, "CACHE", path), self.assertRaises(ValueError):
                list(batch.lines([0]))

    def test_trinket_identity(self):
        with Path("tests/equipped_items.csv").open() as f:
            rows = list(csv.DictReader(f))
        profile = batch.PROFILE.read_text().splitlines()
        for field in ("level", "encoded", "effects", "id"):
            corrupted = [
                {**r, field: "0"} if r["slot"] == "trinket2" else r for r in rows
            ]
            with self.assertRaises(ValueError):
                batch.equipped_trinkets(corrupted, profile)

    def test_reference_and_model_use_same_weapons(self):
        for i, case in enumerate(batch.ROWS):
            gear = dict(
                arg.split("=", 1) for arg in batch.args_for(("raid_random", *case))
            )
            row = next(batch.lines([i], True)).split()
            for hand, slot in enumerate(batch.HANDS):
                expected_id = 249277 if float(row[4 + 4 * hand]) == 124 else 237847
                self.assertIn(f",id={expected_id},", gear[slot])
                self.assertTrue(gear[slot].endswith(",enchant_id=" + row[26 + hand]))
                self.assertEqual("/12693/" in gear[slot], expected_id == 237847)
