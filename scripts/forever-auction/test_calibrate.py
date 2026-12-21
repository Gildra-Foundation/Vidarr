import unittest

from calibrate import SLOTS, COVERAGE, measure, paired


class PairedWeightsTests(unittest.TestCase):
    def test_paired_differences_cancel_noise(self):
        result = paired([60, 200, 80], [65, 205, 85], 10)
        self.assertEqual(result["dpsPerUnit"], 0.5)
        self.assertEqual(result["standardError"], 0.0)

    def test_a_cap_depends_on_the_base_profile(self):
        def dps(hit):
            return [100 + min(hit, 9)*2, 200 + min(hit, 9)*2]
        self.assertEqual(paired(dps(8), dps(10), 2)["dpsPerUnit"], 1.0)
        self.assertEqual(paired(dps(9), dps(11), 2)["identicalFights"], 2)

    def test_overlapping_seeds_fail_before_any_fights(self):
        with self.assertRaisesRegex(ValueError, "independent seed"):
            measure(None, "spec", {}, ["wrist"], ["agility"], [1], [10, 15], 10)

    def test_slots_resolve_on_both_paths(self):
        self.assertEqual(set(SLOTS.values()), set(COVERAGE["slots"]))
        self.assertNotEqual(SLOTS["finger1"], SLOTS["finger2"])
