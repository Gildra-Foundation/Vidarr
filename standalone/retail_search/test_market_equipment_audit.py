from unittest import TestCase
from .market_equipment_audit import group


class MetadataBoundary(TestCase):
    def test_require_the_expected_donor(self):
        for spec, donor in (
            ("holy-paladin", "protection-paladin"),
            ("mistweaver-monk", "windwalker-monk"),
        ):
            name = "eu." + spec
            self.assertEqual(
                group(name, 1, dict(metadataOnly=True, donor=donor)), ("eu", spec, 1)
            )
            for invalid in (
                {},
                {"donor": donor},
                {"metadataOnly": True},
                {"donor": "unrelated", "metadataOnly": True},
            ):
                with self.assertRaises(ValueError):
                    group(name, 1, invalid)

    def test_reject_unexpected_donor_for_combat_profile(self):
        self.assertEqual(group("us.fury-warrior", 11, {}), ("us", "fury-warrior", 11))
        with self.assertRaises(ValueError):
            group("us.fury-warrior", 11, dict(metadataOnly=True, donor="arms-warrior"))
