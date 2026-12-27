"""Small synthetic rule checks. The integration replay requires three addon archives."""

import csv
import gzip
from pathlib import Path
import tempfile
import unittest

from .fury90_market_levels import (
    interpolate,
    legacy,
    measure,
    prepare,
    request,
    underflow,
    write_disputes,
)


class LevelAudit(unittest.TestCase):
    def setUp(self):
        self.db = (
            {92181: [(342, 70), (571, 80)], 16520: [(0, 1), (11, 6), (12, 7)]},
            {250: [47, 564, 80, 1]},
            {47: [88583, 0]},
            {101: (49, 250)},
        )

    def test_rounding_and_domain(self):
        self.assertEqual(interpolate([(0, 2), (2, 3)], 1), 3)
        with self.assertRaisesRegex(ValueError, "outside"):
            interpolate([(0, 2), (2, 3)], 3)

    def test_no_invented_drop_and_no_squish_with_explicit_drop(self):
        row = request(dict(itemId=1, bonusIds=[101], modifiers=[]), dict(ilevel=80))
        self.assertIsNone(row["drop"])
        self.assertTrue(legacy(row, [564] * 3, self.db))
        self.assertFalse(legacy(row, [564, 564, 565], self.db))
        self.assertFalse(legacy(dict(row, drop=90), [564] * 3, self.db))
        self.assertFalse(legacy(dict(row, native=dict(ilevel=79)), [564] * 3, self.db))
        self.db[2][47][1] = -1
        self.assertFalse(legacy(row, [564] * 3, self.db))

    def test_tuning_cap_and_exact_unsigned_value(self):
        native = dict(ilevel=2**32 - 5, gildra_content_tuning_v1=[3, 1])
        row = dict(bonuses=[6656], drop=12, tuning=3, native=native)
        self.assertTrue(underflow(row, self.db))
        self.assertFalse(underflow(dict(row, tuning=4), self.db))
        self.assertFalse(underflow(dict(row, drop=None), self.db))
        native["gildra_content_tuning_v1"] = [3, 0]
        self.assertFalse(underflow(row, self.db))
        native["ilevel"] = 0
        self.assertTrue(underflow(dict(row, bonuses=[6657], drop=11), self.db))

    def test_rejected_lots_must_be_accounted_for_and_effect_free(self):
        market = dict(snapshot="a", realm=1)
        raw = dict(
            market,
            admitted=[],
            counts=dict(outsideGearCatalog=0, equip_requirements_unverified=0),
        )
        eligible = dict(market, candidates=[], counts=dict(eligible=0, unresolved=1))
        extra = dict(market, requirements=[], excluded={})
        with self.assertRaisesRegex(ValueError, "cross-market"):
            prepare(raw, eligible, dict(extra, realm=2), {})
        batch = prepare(raw, eligible, extra, {})
        with self.assertRaisesRegex(ValueError, "missing lots"):
            measure(*batch, ["lvl"], self.db)
        batch[1].append(
            dict(
                lvl=1,
                eligible=False,
                native=dict(quality=0, set_id=0, gildra_no_item_effects=False),
            )
        )
        with self.assertRaisesRegex(ValueError, "review rejected equipment"):
            measure(*batch, ["lvl"], self.db)

    def test_only_disputes_are_exported_and_joined_to_lots(self):
        record = {"snapshot": "s", "realm": 1}
        counts = {"eligible": 3}
        columns = ["a", "b", "c"]
        raw = dict(
            record,
            admitted=[],
            counts=dict(outsideGearCatalog=0, equip_requirements_unverified=0),
        )
        batch = prepare(
            raw,
            dict(record, candidates=[], counts=counts),
            dict(record, requirements=[], excluded={}),
            {},
        )
        common = dict(
            request(dict(itemId=1, bonusIds=[101], modifiers=[]), dict(ilevel=80)),
            eligible=True,
            source=dict(
                key="auction:v",
                lot=[3, 100, 1],
                slots=["HEAD"],
                change=dict(contextId=22, modifiers=[]),
            ),
        )
        batch[1].extend(
            [
                dict(common, a=80, b=80, c=80),
                dict(common, a=564, b=564, c=564),
                dict(common, a=81, b=82, c=80),
            ]
        )
        summary, details = measure(*batch, columns, self.db)
        self.assertEqual(
            (summary["exact"], summary["curve92181"], summary["other"]), (1, 1, 1)
        )
        with tempfile.TemporaryDirectory() as root:
            a, b = Path(root) / "a.gz", Path(root) / "b.gz"
            write_disputes(a, details)
            write_disputes(b, details)
            self.assertEqual(a.read_bytes(), b.read_bytes())
            with gzip.open(a, "rt") as handle:
                (lot,) = csv.DictReader(handle)
            self.assertEqual(
                [
                    lot[k]
                    for k in (
                        "snapshot",
                        "realm",
                        "auction",
                        "variantKey",
                        "contextId",
                        "drop",
                        "native",
                        *columns,
                    )
                ],
                ["s", "1", "3", "auction:v", "22", "", "80", "81", "82", "80"],
            )
            with self.assertRaisesRegex(ValueError, "duplicate disputed auction"):
                write_disputes(b, details * 2)
