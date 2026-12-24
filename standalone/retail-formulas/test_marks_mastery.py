import json
import unittest
from unittest.mock import patch
import marks_accessories as h
from marks_accessories import a


class SentinelControls(unittest.TestCase):
    def test_ranks(self):
        rows = json.loads(a.REFERENCE.read_text())
        self.assertEqual(a.compare(rows, rows), [(0, 0, 0)] * 2)
        for field in ("enchant", "mastery_grants", "mastery_uptime", "seed"):
            with patch.dict(rows[0], {field: rows[0][field] + 1}), self.assertRaises(
                ValueError
            ):
                a.compare(json.loads(a.REFERENCE.read_text()), rows)

    def test_trinkets(self):
        rows = json.loads(h.REFERENCE.read_text())
        width = len(h.GRID)
        for count in (1, 2):
            start = width * (count - 1)
            ref = rows[start : start + width]
            self.assertEqual(h.compare(ref, ref, count, h.SEED + start), (0, 0, 0))
        for field in (
            "guillotine_count",
            "devour_morsel_count",
            "voracious_heart_of_ulatek_uptime",
            "devoured_strength_uptime",
            "lining_uptime",
        ):
            with patch.dict(ref[0], {field: ref[0][field] + 1}), self.assertRaises(
                ValueError
            ):
                h.compare(
                    ref, json.loads(h.REFERENCE.read_text())[width:], 2, h.SEED + width
                )
        with patch.dict(ref[0], trinkets=1), self.assertRaises(ValueError):
            h.compare(ref, ref, 2, h.SEED + width)

    def test_grid_identity(self):
        data = json.loads(h.OUTPUT.read_text())
        for field in ("enchant", "trinkets"):
            with patch.dict(
                data["reference"]["scores"]["0"], {field: 0}
            ), self.assertRaises(ValueError):
                h.replay(data, h.m.load())
