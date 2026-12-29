"""Corrupt one field at a time after the raw files have been authenticated."""

from copy import deepcopy
from pathlib import Path
import unittest

from verify_matrix import allocation, records, verify


class Matrix(unittest.TestCase):
    def test_reservations(self):
        rows, logs = records(Path(__file__).parent / "runs")
        for field in ("workers", "request_bytes", "refinement_workers"):
            with self.subTest(field=field):
                altered = deepcopy(logs[1]["resources"])
                altered[field][0] += 1 << 29
                with self.assertRaises((ValueError, KeyError)):
                    allocation(rows, altered, 8)

    def test_decisions(self):
        rows, _ = records(Path(__file__).parent / "runs")
        self.assertEqual(len(verify(rows)), 38)
        for fields in [
            ("actor", "race"),
            ("actor", "level"),
            ("actor", "weapon_dps", 1),
            ("actor", "equipped_stats", 0, 0),
            ("actor", "owned_variants", 0, "key", "lot"),
            ("audit", "budget"),
            ("audit", "rows"),
            ("audit", "audit", "ordinary", 3),
            ("frozen", "priority_model"),
            ("frozen", "predictions", 0, "price"),
            ("checked", "seed"),
            ("checked", "ranking", 0, "gain_pct"),
            ("checked", "ranking", 1, "lots", 0),
            ("summary", "leader"),
            ("summary", "unresolved"),
        ]:
            with self.subTest(path=fields):
                changed = deepcopy(rows)
                target = changed[-1]
                for part in fields[:-1]:
                    target = target[part]
                field = fields[-1]
                old = target[field]
                if isinstance(old, bool):
                    target[field] = not old
                elif isinstance(old, str):
                    target[field] = "human"
                else:
                    target[field] = old + 1
                with self.assertRaises((ValueError, KeyError)):
                    verify(changed)


if __name__ == "__main__":
    unittest.main()
