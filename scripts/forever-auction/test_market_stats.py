import unittest

from market_stats import changes_for, market_components


class MarketRatingsTests(unittest.TestCase):
    def test_fractional_ratings_keep_their_units(self):
        self.assertEqual(changes_for("StatHitRating", 1, "spec"),
                         {"meleeHit": 0.1, "spellHit": 0.1})
        self.assertEqual(changes_for("StatCritRating", 7, "spec"),
                         {"meleeCrit": 0.5, "spellCrit": 0.5, "rangedCrit": 0.5})
        self.assertEqual(changes_for("StatDefenseRating", 1, "paladin"), {"defense":1})
        for stat, native, denominator in (
            ("StatParryRating","parry",15), ("StatDodgeRating","dodge",12),
            ("StatBlockRating","block",5)
        ):
            self.assertEqual(changes_for(stat, denominator, "spec"), {native:1})

    def test_combined_item_and_paladin_channels(self):
        self.assertEqual(market_components({"0":7, "17":10, "18":14}, "paladin"),
                         {"strength":7, "meleeHit":1, "spellHit":1, "meleeCrit":1, "spellCrit":1})
        self.assertEqual(market_components({"0":3, "18":14}, "spec")["rangedCrit"], 1)

    def test_untranslated_units_cannot_be_scored_as_zero(self):
        for raw in ({"19":1}, {"99":1}, {0:3, "0":5}, {0.5:9}, {"0":float("nan")}):
            with self.assertRaises(ValueError):
                market_components(raw, "spec")
