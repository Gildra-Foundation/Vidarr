import unittest

from .fury90_import import SLOTS
from .fury90_inputs import Placement
from .fury90_outfits import Outfit, fixed, verify_levels
from .fury90_picker import ratios, shortlist


def pick(slot, n, cost=1):
    return Placement(
        slot,
        str(n),
        f"{slot}=item{n}",
        100,
        ((cost, n),),
        dict(itemId=n, uniqueEquipped=True),
        None,
    )


class Outfits(unittest.TestCase):
    def test_pairs_and_all_depths(self):
        offers = [pick(slot, i) for i, slot in enumerate(SLOTS, 1)]
        rows = list(fixed([], offers))
        self.assertEqual(len([v for v in rows if len(v.picks) == 2]), 120)
        self.assertEqual(set(len(v.picks) for v in rows), set(range(1, 17)))
        self.assertEqual(max(v.cost for v in rows), 16)

    def test_unique_conflict_resolved_by_joint_purchase(self):
        left = pick("FINGER_1", 1)
        right = pick("FINGER_2", 2)
        base = [dict(left.equip, slotType="FINGER_2")]
        offers = [
            pick(slot, i)
            for i, slot in enumerate(SLOTS, 3)
            if not slot.startswith("FINGER_")
        ]
        rows = list(fixed(base, [left, right, *offers]))
        self.assertNotIn((left,), [row.picks for row in rows])
        self.assertIn((left, right), [row.picks for row in rows])

    def test_preserve_exact_level_order(self):
        picks = pick("NECK", 1), pick("CHEST", 2)
        outfit = Outfit(picks, ())
        self.assertEqual(outfit.commands, ("CHEST=item2", "NECK=item1"))
        verify_levels(outfit, dict(levels=[100, 100]))
        with self.assertRaises(ValueError):
            verify_levels(outfit, dict(levels=[100, 90]))
        with self.assertRaises(ValueError):
            ratios({outfit.commands: outfit}, {(): dict(dps=100, base=100)})

    def test_cost_tie_and_stock(self):
        rows = {}
        for i in range(1, 6):
            offer = pick("HEAD", i)
            o = Outfit((offer,), (("HEAD", str(i), i, i),))
            rows[o.commands] = o
        scores = {k: (0.8 if i == 0 else 0.9) for i, k in enumerate(rows)}
        self.assertEqual(list(shortlist({0: rows}, scores, 2)[0]), list(rows)[1:3])
