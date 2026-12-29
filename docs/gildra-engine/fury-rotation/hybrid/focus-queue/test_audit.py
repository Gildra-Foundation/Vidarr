"""Inject corruptions after reading the raw evidence."""

from copy import deepcopy
from pathlib import Path
import unittest

from audit import F, N, SEED, compare, load


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = Path(__file__).parent / "runs"
        cls.a, cls.b = [load(base / mode)[0][3] for mode in ("full", "focus")]

    def test_confidence_can_change_with_same_winner(self):
        row = compare(self.a, self.b, N, F, SEED)
        self.assertEqual(row["change"], 0)
        self.assertEqual((row["unresolved_before"], row["unresolved"]), (1, 0))
        self.assertEqual(self.b["focus"]["excluded"], [2])
        self.assertEqual(self.a["checked"]["ranking"][0]["index"], 2)

    def test_corruption(self):
        for path in [
            ("actor", "level"),
            ("audit", "realm"),
            ("frozen", "final_offset"),
            ("checked", "ranking", 1, "price"),
            ("refined", "ranking", 1, "se"),
            ("focus", "retained", 0),
            ("focus", "excluded", 0),
            ("final", "ranking", 1, "dps"),
            ("final", "seed"),
            ("final", "ranking", 1, "vs_leader", "se_dps"),
            ("summary", "leader"),
            ("summary", "unresolved"),
        ]:
            with self.subTest(path=path):
                data = deepcopy(self.b)
                obj = data
                for field in path[:-1]:
                    obj = obj[field]
                obj[path[-1]] += 1
                with self.assertRaises(ValueError):
                    compare(self.a, data, N, F, SEED)


if __name__ == "__main__":
    unittest.main()
