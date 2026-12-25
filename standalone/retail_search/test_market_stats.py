import json
from pathlib import Path
import tempfile
import unittest
from .market_stats import vector
from .market_donors import identity
from .market_metadata import page_status


class MarketStats(unittest.TestCase):
    def test_only_stock_can_change_without_invalidating_inputs(self):
        req = dict(
            key="same",
            change=dict(
                slot="finger1",
                itemId=2,
                contextId=1,
                bonusIds=[3, 4],
                modifiers=[dict(type=28, value=22)],
            ),
            lots=[[11, 1]],
        )
        key = identity(req)
        self.assertEqual(key, identity(dict(req, lots=[[22, 5]])))
        for delta in [
            dict(slot="finger2"),
            dict(contextId=0),
            dict(itemId=1),
            dict(bonusIds=[4, 3]),
            dict(modifiers=[]),
        ]:
            self.assertNotEqual(
                key, identity(dict(req, change={**req["change"], **delta}))
            )

    def test_stat_layout_and_oracle_are_separate(self):
        row = dict(
            itemLevel=20,
            quality=2,
            itemClassId=4,
            itemSubclassId=1,
            inventoryType=5,
            enhancements=dict(status="verified", socketBonusId=4138),
            stats=dict(
                agiint=10, stamina=3, mastery_rating=2, spell_power=1, parry_rating=9
            ),
            appliedStatsV1=[0] * 46,
        )
        inputs = vector(row)[:-46]
        self.assertEqual(
            inputs,
            (
                20,
                2,
                4,
                1,
                5,
                4138,
                0,
                0,
                0,
                10,
                0,
                0,
                0,
                3,
                0,
                0,
                2,
                0,
                0,
                0,
                0,
                0,
                1,
                0,
                0,
                9,
            ),
        )
        row["appliedStatsV1"][29] = 70
        self.assertEqual(inputs, vector(row)[:-46])
        for bad in [
            dict(armor=10),
            dict(unexpected=2),
            dict(strength=-1),
            dict(agility=0.1),
        ]:
            with self.assertRaises(ValueError):
                vector(dict(row, stats=bad))

    def test_pre_legacy_cache_is_not_a_raw_donor(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "page"
            path.write_text(json.dumps(dict(build="build", source="src")))
            with self.assertRaisesRegex(ValueError, "stale raw stat"):
                page_status(path, [], "src", "build", False, "", raw_version=2)
