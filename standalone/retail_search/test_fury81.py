import unittest

from .fury81_confirm import validate
from .fury81_probe import command, profile


class Thane(unittest.TestCase):
    def test_exact_profile_and_unsorted_bonuses(self):
        self.assertIn("level=81\nrace=blood_elf\nspec=fury", profile())
        self.assertEqual(
            command(
                dict(itemId=1, bonusIds=[3, 2, 3], modifiers=[dict(type=9, value=81)]),
                "trinket2",
            ),
            "trinket2=,id=1,source=local,drop_level=81,bonus_id=3/2/3",
        )

    def test_confirmations_preserve_other_slots(self):
        base = dict(gear={"head": dict(id=1)}, consumes=dict(food="x"))
        validate(dict(parts=[]), base, base, {})
        with self.assertRaisesRegex(ValueError, "consumables"):
            validate(dict(parts=[]), dict(base, consumes={}), base, {})
        with self.assertRaisesRegex(ValueError, "unintended"):
            validate(dict(parts=[]), dict(base, gear={"head": dict(id=2)}), base, {})
        with self.assertRaisesRegex(ValueError, "missing slot"):
            validate(dict(parts=[dict(slot="wrist")]), base, base, {})
