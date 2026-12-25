from unittest import TestCase
from unittest.mock import patch
from .market_set_combat import measure, validate_receipt


class ReceiptTests(TestCase):
    def setUp(self):
        self.row = dict(
            count=2,
            spell=45,
            gained=[45],
            total=12500000,
            purchases=[
                ["HEAD", 1, "key1", 15, 10000000],
                ["HANDS", 2, "key2", 16, 2500000],
            ],
        )

    def test_exact_budget_and_duplicate_auction(self):
        validate_receipt(self.row)
        self.row["purchases"][1][3] = 15
        with self.assertRaises(ValueError):
            validate_receipt(self.row)

    def test_donor_never_enters_combat(self):
        for marker in ({"metadataOnly": True}, {"donor": "windwalker-monk"}):
            with self.assertRaisesRegex(ValueError, "metadata-only"):
                validate_receipt({**self.row, **marker})

    def test_over_budget(self):
        self.row["purchases"][1][4] += 1
        self.row["total"] += 1
        with self.assertRaises(ValueError):
            validate_receipt(self.row)

    def test_duplicate_piece(self):
        self.row["purchases"][1][1] = 1
        with self.assertRaises(ValueError):
            validate_receipt(self.row)

    @patch("retail_search.market_set_combat.simulate")
    def test_every_equipped_piece_checked(self, simulate):
        gear = {
            "wrists": {"id": 1, "set_id": 13, "unknown_bonus_count": 0},
            "hands": {"id": 2, "set_id": 13, "unknown_bonus_count": 0},
        }
        simulate.return_value = {"gear": gear, "collected_data": {"dps": {"mean": 42}}}
        job = {"expected": [("wrist", 1, 13), ("hands", 2, 13)]}
        self.assertEqual(measure(None, None, job), 42)
        gear["hands"]["set_id"] = 14
        with self.assertRaises(ValueError):
            measure(None, None, job)

    def test_retained_members_do_not_count_twice(self):
        self.row.update(retainedIds=[3], count=3)
        validate_receipt(self.row)
        for ids in ([1], [2], [3, 3], [0], [-1], ["3"], None):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                validate_receipt(dict(self.row, retainedIds=ids))

    @patch("retail_search.market_set_combat.simulate")
    def test_retained_gear_must_survive_simulation(self, simulate):
        gear = {
            "head": {"id": 1, "set_id": 13, "unknown_bonus_count": 0},
            "hands": {"id": 3, "set_id": 13, "unknown_bonus_count": 0},
        }
        simulate.return_value = {"gear": gear, "collected_data": {"dps": {"mean": 42}}}
        job = {"expected": [("head", 1, 13), (None, 3, 13)]}
        self.assertEqual(measure(None, None, job), 42)
        del gear["hands"]
        with self.assertRaisesRegex(ValueError, "retained"):
            measure(None, None, job)
