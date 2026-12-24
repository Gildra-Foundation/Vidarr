"""Offline agreement between the static snapshot and the native SimC arguments."""

import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch
import mid2_batch as m


class Mid2Inputs(TestCase):
    def test_orders_and_rank_pairs(self):
        rows = [s.split() for s in m.lines(range(len(m.ROWS)))]
        self.assertEqual(len(set(map(tuple, rows))), 18)
        for i, row in enumerate(rows):
            self.assertEqual(len(row), 29)
            self.assertEqual(list(map(float, row[:4])), [1007, 1167, 1018, 262])
            self.assertEqual(list(map(float, row[12:14])), [1711, 2602])
            args = dict(s.split("=", 1) for s in m.options(i))
            self.assertTrue(set(m.SLOTS).issubset(args))
            self.assertIn("omnium_talents", args)
            for j, slot in enumerate(m.SLOTS[-2:]):
                key = 268213 if float(row[4 + 4 * j]) == 207 else 237847
                self.assertIn(f",id={key},", args[slot])
                self.assertEqual(
                    args[slot].partition(",enchant_id=")[2] or "0", row[26 + j]
                )

    def test_reject_stale_effects(self):
        with tempfile.TemporaryDirectory() as root:
            data = json.loads(m.CACHE.read_text())
            data["items"]["off_hand"]["encoded"] = data["items"]["off_hand"][
                "encoded"
            ].replace("/13771", "")
            path = Path(root) / "bad.json"
            path.write_text(json.dumps(data))
            with patch.object(m, "CACHE", path), self.assertRaises(ValueError):
                m.load()
