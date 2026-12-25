import unittest
from .weapon_replay import outcome


class WeaponReplayTest(unittest.TestCase):
    def test_only_rounded_endpoints_can_restore_an_absent_block(self):
        row = dict(itemLevel=1, quality=2)
        w = dict(minDamage=0, maxDamage=0, dps=0, speedSeconds=1.8, combatDps=0.20182)
        self.assertEqual(outcome(row, (1, 2, w)), "rounded")
        self.assertEqual(outcome(row, None), "missing")
        for changed in (dict(combatDps=0), dict(maxDamage=1), dict(speedSeconds=3)):
            self.assertEqual(outcome(row, (1, 2, w | changed)), "conflict")
        self.assertEqual(outcome(row, (1, 3, w)), "conflict")

    def test_old_report_must_agree_on_every_available_weapon_field(self):
        w = dict(minDamage=1, maxDamage=2, dps=0.75, speedSeconds=2)
        row = dict(itemLevel=2, quality=1, weapon=w)
        cached = (2, 1, w | dict(combatDps=0.7))
        self.assertEqual(outcome(row, cached), "matched")
        self.assertEqual(
            outcome(row | dict(weapon=w | dict(speedSeconds=1.9)), cached), "conflict"
        )
