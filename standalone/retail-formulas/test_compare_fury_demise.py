import unittest
from unittest.mock import patch
from compare_fury_demise import SOURCES, changes, compare


def sparse(auto, execute, reference_mh, reference_oh, reference_execute):
    row = {f"{k}_dps": 0.0 for k in SOURCES}
    row.update(
        {f"simc_{name}_dps": 0.0 for names in SOURCES.values() for name in names}
    )
    row.update(
        auto_dps=auto,
        execute_dps=execute,
        dps=auto + execute,
        simc_auto_attack_mh_dps=reference_mh,
        simc_auto_attack_oh_dps=reference_oh,
        simc_execute_dps=reference_execute,
        simc_dps=reference_mh + reference_oh + reference_execute,
    )
    return row


class ChangeTest(unittest.TestCase):
    def test_components_use_the_respective_original_total(self):
        before = sparse(60, 40, 70, 30, 100)
        after = sparse(50, 60, 55, 35, 108)
        self.assertEqual(changes(before, after)[:3], (10.0, -1.0, 11.0))
        parts = changes(before, after)[3]
        self.assertEqual((parts["auto"], parts["execute"]), (-5.0, 16.0))
        after["simc_execute_dps"] -= 1.0
        with self.assertRaises(ValueError):
            changes(before, after)

    def test_requires_matching_profiles_and_exact_talent_difference(self):
        with patch(
            "compare_fury_demise.audit",
            side_effect=[({}, {(100, "low"): {}}), ({}, {(15, "low"): {}})],
        ):
            with self.assertRaises(ValueError):
                compare(None, None)
        with patch(
            "compare_fury_demise.audit", return_value=({}, {(100, "low"): {}})
        ), patch("compare_fury_demise.actor", return_value=""):
            with self.assertRaises(ValueError):
                compare(None, None)
