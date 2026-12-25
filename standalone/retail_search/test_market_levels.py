from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .market_levels import emit, samples


class MarketLevelsTest(unittest.TestCase):
    def test_partial_catalog_is_not_a_complete_sample(self):
        with TemporaryDirectory() as work:
            with self.assertRaisesRegex(ValueError, "incomplete sample plans"):
                samples(Path(work), Path(__file__), StringIO())

    def test_invalid_armor_cannot_round_to_an_apparent_match(self):
        request = dict(
            key="v",
            itemClassId=4,
            itemSubclassId=1,
            inventoryType=1,
            change=dict(itemId=1, modifiers=[], bonusIds=[]),
        )
        for value in (0.25, -1, True):
            stats = [0] * 46
            stats[36] = value
            with self.assertRaisesRegex(ValueError, "invalid native armor"):
                emit(
                    StringIO(),
                    "actor",
                    request,
                    dict(appliedStatsV1=stats),
                    "native_resolved",
                )

    def test_duplicate_drop_modifiers_are_not_silently_merged(self):
        request = dict(change=dict(modifiers=[dict(type=9, value=n) for n in (10, 70)]))
        with self.assertRaisesRegex(ValueError, "unknown modifiers"):
            emit(StringIO(), "actor", request, {}, "native_error")
