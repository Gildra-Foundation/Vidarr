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

    def test_independent_power_channels(self):
        self.assertEqual(market_components({14:16,15:16}, "spec"), {"attackPower":16})
        self.assertEqual(market_components({14:16,15:21}, "spec"), {"attackPower":16,"rangedAttackPower":5})
        self.assertEqual(changes_for("StatAttackPower", 4, "spec"), {"attackPower":4,"rangedAttackPower":-4})
        self.assertEqual(changes_for("StatSpellDamage", 18, "spec"), {"spellPower":18,"spellDamageOnly":18})
        self.assertEqual(changes_for("StatSpellDamage", 18, "paladin"), {"spellPower":18})
        self.assertEqual(market_components({4:32,5:14}, "spec"),
                         {"healingPower":32, "spellPower":14, "spellDamageOnly":14})
        self.assertEqual(market_components({6:1,7:2,8:3,9:4,10:5,11:6}, "spec"),
                         dict(arcanePower=1,firePower=2,frostPower=3,holyPower=4,naturePower=5,shadowPower=6))
        self.assertEqual(market_components({32:1,33:2,34:3,35:4,36:5}, "spec"),
                         dict(arcaneResistance=1,fireResistance=2,frostResistance=3,natureResistance=4,
                              shadowResistance=5))
