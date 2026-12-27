import unittest

from .fury90_import import archive
from .fury90_jade import evidence


class JadeAllocation(unittest.TestCase):
    def setUp(self):
        _, self.items, _ = archive()

    def test_only_the_five_tier_pieces_change(self):
        table = evidence(self.items)
        self.assertEqual(len(table), 5)
        self.assertEqual(
            table["head"], dict(simc=[133, 58, 0, 0], armory=[124, 0, 67, 0])
        )
        self.assertEqual(
            [
                sum(r["armory"][i] - r["simc"][i] for r in table.values())
                for i in range(4)
            ],
            [-152, 269, 13, -128],
        )

    def test_reject_unverified_modifiers_and_ratings(self):
        piece = self.items["legs"]
        piece["modifiers"] = [{"type": 64, "value": 1}]
        with self.assertRaisesRegex(ValueError, "Jade"):
            evidence(self.items)
        del piece["modifiers"]
        stat = next(v for v in piece["stats"] if v["type"]["type"] == "HASTE_RATING")
        stat["value"] += 1
        with self.assertRaisesRegex(ValueError, "discrepancy"):
            evidence(self.items)
        stat["value"] -= 1
        piece["level"]["value"] -= 1
        with self.assertRaisesRegex(ValueError, "stamina"):
            evidence(self.items)
