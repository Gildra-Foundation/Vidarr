import unittest

from verify_native_eye import check_actions


class NativeEyeTest(unittest.TestCase):
    def test_only_direct_hits_can_trigger(self):
        actions = {name: [10, 15, 100] for name in (
            "Fireball", "Pyroblast", "Scorch", "Combustion", "Ignite", "Item - Robe of the Archmage"
        )}
        eye = "Item - Cursed Murloc Eye"
        self.assertEqual(check_actions(actions | {eye: [25, 22, 42]}), (25, 22, 42))
        for counts in ([14, 14, 20], [31, 30, 60], [25, 26, 42], [25, 22, 0]):
            with self.subTest(counts=counts), self.assertRaises(ValueError):
                check_actions(actions | {eye: counts})
        with self.assertRaises(ValueError):
            check_actions(actions | {eye: [25, 22, 42], "Unexpected": [1, 1, 1]})
