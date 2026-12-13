import unittest

from verify_second_wind import check


class WindEvents(unittest.TestCase):
    def test_partial_use_and_cap(self):
        check("paladin-retribution", 2, 749, 7100, 7100*126, 7100*125)
        check("mage-fire", 0, 750, 7500, 7500*63, 7500*63)
        check("rogue-combat", 0, 0, 0, 0, 0)

    def test_wrong_resource_amount_or_multiplicity(self):
        for args in [(0, 750, 750, 750*30, 750*30), (2, 1, 10, 630, 630),
                     (0, 1, 11, 693, 693), (0, 1, 1, 63, 64), (0, 1, 1, 63, float("nan")),
                     (0, 751, 751, 751*63, 1), (0, True, 1, 63, 63)]:
            with self.assertRaises(ValueError):
                check("mage-fire", *args)
        with self.assertRaises(ValueError):
            check("warrior-fury", 0, 1, 1, 63, 63)
