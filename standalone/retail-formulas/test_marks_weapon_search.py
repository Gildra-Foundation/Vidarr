import json
import unittest
from unittest.mock import patch

import marks_weapon_search as z


class BowControls(unittest.TestCase):
    def test_driver_count_and_ratings(self):
        cache = z.load_cache()
        bow, plain = cache["bows"][:2]
        self.assertEqual(z.w.totals(cache, bow), [1801, 1163, 333, 1447, 107])
        for n in z.w.STREAM:
            self.assertEqual(z.w.venom_sources(cache, bow, n), 1 + (n == 5))
            self.assertEqual(z.w.venom_sources(cache, plain, n), int(n == 5))
            self.assertEqual(len(z.tier_ids(cache, n)), n)

    def test_bad_cache(self):
        cache = z.load_cache()
        for row, key, value in [
            (cache["rest"]["chest"], "item", cache["rest"]["legs"]["item"]),
            (cache["rest"]["head"], "stats", [-1, 0, 0, 0, 0]),
            (cache["bows"][1], "weapon_sum", 0),
            (cache["bows"][1], "item", "a,id=249288,bonus_id=13708,ilevel=344"),
            (cache["bows"][0], "driver", 0),
        ]:
            with patch.dict(row, {key: value}), patch.object(z.w, "CACHE") as fixture:
                fixture.read_text.return_value = json.dumps(cache)
                with self.assertRaises(ValueError):
                    z.load_cache()

    def test_reference_seeds_and_damage(self):
        rows = json.loads(z.w.REFERENCE.read_text())
        self.assertEqual(z.compare(rows, rows), (0, 0, 0))
        with self.assertRaises(ValueError):
            z.compare(rows, rows, 2)
        with self.assertRaises(ValueError):
            z.compare(rows, rows[::-1])
        rows[0]["sources"]["auto_shot"] += 1
        with self.assertRaises(ValueError):
            z.compare(rows, rows)

    def test_replay_rejects_mismatched_metadata(self):
        data = json.loads(z.OUTPUT.read_text())
        cache = z.load_cache()
        scores = data["reference"]["scores"]
        with self.assertRaises(ValueError):
            z.replay(data, cache, 2)
        for key, value in [("seed", 0), ("n", 1), ("se", float("nan")), ("id", 0)]:
            with patch.dict(scores["1"], {key: value}), self.assertRaises(ValueError):
                z.replay(data, cache)
        with patch.dict(scores, {"01": scores["1"]}), self.assertRaises(ValueError):
            z.replay(data, cache)
