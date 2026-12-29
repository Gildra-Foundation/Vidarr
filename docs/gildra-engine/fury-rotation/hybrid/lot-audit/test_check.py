"""Small independent controls, including paths not present in the two TSVs."""

from copy import deepcopy
import unittest

from check import decide, intake, key, opportunity, pairs, verify_row


class Audit(unittest.TestCase):
    def setUp(self):
        self.raw = dict(
            id=29, item=dict(id=81, bonus_lists=[7, 3, 7]), buyout=9, quantity=1
        )
        self.trace = [
            29,
            81,
            9,
            1,
            1,
            "head",
            dict(level=120, stats=[8, 6, 0, 0, 3, 0], weapon=None),
        ]
        self.levels = {key(self.raw["item"]): 120}

    def test_exact_budget_bid_only_and_pet(self):
        catalog = {81: 1}
        self.assertEqual(intake(self.raw, 9, catalog), 1)
        self.assertEqual(intake(self.raw, 8, catalog), "over_budget")
        del self.raw["buyout"]
        self.raw["bid"] = 1
        self.assertEqual(intake(self.raw, 9, catalog), "bid_only")
        self.raw["item"]["pet_species_id"] = 42
        self.assertEqual(intake(self.raw, 9, catalog), "pet")

    def test_fury_proficiency_and_shared_slots(self):
        self.assertEqual(opportunity([4, 3, 20]), 0)
        self.assertEqual(opportunity([4, 4, 20]), 1 << 3)
        self.assertEqual(opportunity([4, 0, 11]), (1 << 9) | (1 << 10))
        self.assertEqual(opportunity([4, 0, 12]), (1 << 11) | (1 << 12))
        self.assertEqual(opportunity([2, 8, 17]), (1 << 14) | (1 << 15))
        self.assertEqual(opportunity([2, 7, 17]), 0)

    def test_both_builds_and_character_requirements(self):
        kinds = [[4, 4, 1]] * 2
        fields = ["0"] * 13 + ["1"]
        self.assertEqual(decide(kinds, [fields] * 2), 1)
        for i, v, reason in [
            (0, 2, "class"),
            (1, 1, "race"),
            (3, 10, "unverified_requirement"),
            (9, 2, "faction"),
        ]:
            other = fields.copy()
            other[i] = str(v)
            self.assertEqual(decide(kinds, [fields, other]), "catalog_incomplete")
            self.assertEqual(decide(kinds, [other] * 2), reason)

    def test_reject_substitutions_including_bonus_reordering(self):
        verify_row(self.raw, self.trace, 1, self.levels)
        for i, bad in enumerate([20, 96, 10, 2, 8, "chest", None]):
            mutant = self.trace.copy()
            mutant[i] = bad
            with self.assertRaises(ValueError):
                verify_row(self.raw, mutant, 1, self.levels)
        self.raw["item"]["bonus_lists"].sort()
        with self.assertRaises(ValueError):
            verify_row(self.raw, self.trace, 1, self.levels)

    def test_do_not_turn_a_stack_into_one_item(self):
        self.trace[3] = self.raw["quantity"] = 2
        with self.assertRaises(ValueError):
            verify_row(self.raw, self.trace, 1, self.levels)
        self.trace[5] = "unverified_quantity"
        verify_row(self.raw, self.trace, 1, self.levels)

    def test_cheapest_tie_price_aggregate_budget_and_no_duplicate_finalists(self):
        offers = {
            9: ("head", 100, 2, 1, (4, 0, 0, 0, 0, 0)),
            2: ("head", 100, 2, 1, (4, 0, 0, 0, 0, 0)),
            3: ("chest", 101, 3, 1, (4, 0, 0, 0, 0, 0)),
        }
        predictions = [
            dict(index=2, lots=[0, 3], price=3, priority=4.0),
            dict(index=1, lots=[2, 0], price=2, priority=3.0),
        ]
        frozen = dict(feasible=4, unique=3, predictions=predictions)
        self.assertEqual(pairs(offers, 4, frozen), (4, 3, 2))
        with self.assertRaises(ValueError):
            pairs(offers, 5, frozen)
        for change in [
            dict(lots=[9, 0]),
            dict(price=3),
            predictions[0],
            dict(priority=5.0),
            dict(index=0),
        ]:
            mutant = deepcopy(frozen)
            mutant["predictions"][1].update(change)
            with self.assertRaises(ValueError):
                pairs(offers, 4, mutant)


if __name__ == "__main__":
    unittest.main(verbosity=2)
