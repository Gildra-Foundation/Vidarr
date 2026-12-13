import unittest
from types import SimpleNamespace
from unittest.mock import patch

from verify_dev_hands import native_result, series


class CreaturePreview(unittest.TestCase):
    def run_case(self, case, response):
        player = SimpleNamespace(faction=1)
        with patch("verify_dev_hands.compare", side_effect=[response]) as compare:
            result = native_result(None, case, player, {"changes": []})
            self.assertTrue(compare.call_args.kwargs["verify"])
            self.assertEqual(compare.call_args.kwargs["slots"], [case["index"]])
            return result

    def test_target_and_bonus_must_match(self):
        for case in series(True)[1]:
            if case["declined"]:
                error = ValueError("Unverified creature placement")
                self.assertEqual(self.run_case(case, error), {"unsupported": True})
                with self.assertRaises(ValueError):
                    self.run_case(case, ValueError("Missing simulator"))
                continue
            active = case["creature"] == "Humanoid"
            expected = {"bonusActive": active, "targetType": 6 if active else 3}
            self.assertEqual(self.run_case(case, expected), expected)
            with self.assertRaises(ValueError):
                self.run_case(case, expected | {"bonusActive": not active})
            with self.assertRaises(ValueError):
                self.run_case(case, expected | {"targetType": 0})
            with self.assertRaises(ValueError):
                self.run_case(case, ValueError("Unverified creature placement"))
