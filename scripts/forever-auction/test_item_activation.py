import unittest

from verify_item_activation import check_trace, alternate, COMBAT, FURY


class ActivationTest(unittest.TestCase):
    def test_skeleton_requires_both_damage_and_changed_scores(self):
        for active in (True, False):
            row = dict(full="used", actual="used", stripped="off" if active else "used",
                       metrics=dict(complete=100, taken=0, harmful=0, pets=[14 if active else 0]))
            check_trace(row, active)
            for changed in (dict(actual="other"), dict(stripped="used" if active else "off"),
                            dict(metrics=row["metrics"] | dict(pets=[0 if active else 14])),
                            dict(metrics=row["metrics"] | dict(pets=[float("nan")]))):
                with self.assertRaises(ValueError):
                    check_trace(row | changed, active)

    def test_inversion_leaves_original_unchanged(self):
        original = {"raid":{"parties":[{"players":[{"rotation":{"priorityList":[]}}]}]}}
        changed = alternate(original, FURY)
        self.assertNotEqual(original, changed)
        self.assertEqual(alternate(changed, COMBAT), original)
        with self.assertRaises(ValueError):
            alternate(changed, FURY)
        with self.assertRaises(ValueError):
            alternate(original, COMBAT)
