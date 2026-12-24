import json
import unittest
from unittest.mock import patch

import marks_armor as m


class Armor(unittest.TestCase):
    def test_grid(self):
        cache = m.load()
        self.assertEqual(len(set(m.GRID)), 48)
        self.assertEqual(m.effects(cache), (m.z.tier_ids(m.z.load_cache(), 5), 4, 2))
        self.assertEqual(
            m.w.totals(cache, cache["bows"][0]), [1718, 1083, 349, 1484, 123]
        )
        for pair in m.RINGS:
            gear = m.gear_for(pair)
            for k, rank in enumerate(pair, 1):
                item = gear[f"finger{k}"]
                self.assertEqual("enchant_id=" in item, bool(rank))
                if rank:
                    self.assertTrue(item.endswith(f",enchant_id={rank}"))

    def test_unknown_armor(self):
        cache = m.load()
        for slot, needle in [
            ("wrists", "12384"),
            ("waist", "12384"),
            ("neck", "13708"),
            ("chest", "13708"),
            ("head", "240967"),
            ("legs", "8159"),
        ]:
            row = cache["rest"][slot]
            with patch.dict(
                row, item=row["item"].replace(needle, "99999")
            ), self.assertRaises(ValueError):
                m.effects(cache)
        del cache["rest"]["feet"]
        with self.assertRaises(ValueError):
            m.effects(cache)

    def test_trigger_and_control_identity(self):
        rows = json.loads(m.REFERENCE.read_text())
        self.assertEqual(m.compare(rows, rows), (0, 0, 0))
        changed = [dict(x) for x in rows]
        changed[0]["lining_uptime"] += 1
        with self.assertRaises(ValueError):
            m.compare(changed, rows)
        with self.assertRaises(ValueError):
            m.compare(rows, rows[::-1])

    def test_close_control_does_not_count_as_a_win(self):
        d = json.loads(m.Path("tests/marks_mid2_close_search.json").read_text())
        self.assertFalse(d["reference"]["final"]["resolved"])
        self.assertIsNone(m.z.measure(d["model"], d["reference"], "1").retained)
        with self.assertRaises(ValueError):
            m.z.replay(d, m.z.load_cache(), 5, True, False)

    def test_interpolation_detects_drift(self):
        a, b = [json.loads(path.read_text()) for path in (m.OUTPUT, m.DIRECT)]
        self.assertLess(m.reuse_check(a, b)[0], 1e-10)
        for field in ("dps", "se", "seed", "n"):
            row = b["model"]["scores"]["24"]
            with patch.dict(row, {field: row[field] + 1}), self.assertRaises(
                ValueError
            ):
                m.reuse_check(a, b)
