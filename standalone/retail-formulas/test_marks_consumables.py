import json
import unittest
from unittest.mock import patch
import marks_consumable_grid as g
import marks_consumable_budget as b
from marks_consumable_grid import c, m


class Consumables(unittest.TestCase):
    def test_static_grants(self):
        effects = c.load()
        self.assertEqual(c.bonuses(effects, 4), [75, 181, 16, 0, 0])
        self.assertEqual(c.bonuses(effects, 0), [0] * 5)
        with self.assertRaises(ValueError):
            c.bonuses(effects, 5)

    def test_control_identity(self):
        cache = m.load()
        rows = json.loads(c.REFERENCE.read_text())
        self.assertEqual(c.compare(cache, rows, rows), (0, 0, 0))
        for key, value in (("stats", [0] * 5), ("stage", 3), ("seed", 0), ("id", 1)):
            with patch.dict(rows[-1], {key: value}), self.assertRaises(ValueError):
                c.compare(cache, rows, rows)

    def test_budget_identity(self):
        data = json.loads(b.OUTPUT.read_text())
        data["models"].popitem()
        with self.assertRaises(ValueError):
            b.replay(data, m.load())

    def test_grid_identity(self):
        data = json.loads(g.OUTPUT.read_text())
        data["reference"]["scores"]["0"]["rings"] = [0, 0]
        with self.assertRaises(ValueError):
            g.replay(data, m.load())
