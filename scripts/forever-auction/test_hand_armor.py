"""Restrict native armor replay to the measured item, preset and slot."""

import json
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

from calibrate import digest
from native_armor import ARMOR, BONUS
from native_hand_controls import (
    ARMOR_HASH,
    ARMOR_TABLE,
    PLACEMENT_SLOTS,
    STANDARD_HASH,
    STANDARD_TABLE,
    bind,
    checked_row,
    read_table,
)
from native_loot import engine_id
from variants import MarketCatalog


class ArmorPlacements(unittest.TestCase):
    def setUp(self):
        items = json.loads(
            Path(__file__).with_name("hand-armor-controls.json").read_bytes()
        )
        self.catalog = MarketCatalog(items, [])
        self.table = read_table(ARMOR_TABLE, ARMOR_HASH)
        self.controls = read_table(STANDARD_TABLE, STANDARD_HASH)["controls"]

    def select(self, spec, ident, slot):
        engine, race, items = self.controls[spec]
        wire = next(k for k, v in PLACEMENT_SLOTS.items() if v == slot)
        change = {"slot": wire, "item": {"id": ident}}
        return bind(
            spec,
            engine,
            {"race": race},
            dict(items),
            SimpleNamespace(catalog=self.catalog),
            None,
            [change],
        )[3]

    def test_exact_domain_and_preservation(self):
        approved = {(s, i, k): h for s, i, k, h in self.table["placements"]}
        self.assertEqual(len(approved), 17)
        original = deepcopy(self.catalog.items)
        for spec, (engine, _, _) in self.controls.items():
            for ident, item in self.catalog.items.items():
                for slot in PLACEMENT_SLOTS.values():
                    with self.subTest(spec=spec, ident=ident, slot=slot):
                        key = spec, ident, slot
                        if key not in approved:
                            with self.assertRaises(ValueError):
                                self.select(*key)
                            continue
                        t = self.select(*key)
                        row = checked_row(
                            t,
                            self.catalog,
                            engine,
                            spec,
                            slot,
                            ident,
                            engine_id(engine, ident),
                        )
                        self.assertEqual(digest(row), approved[key])
                        raw = item["scalingOptions"]["0"]["stats"]
                        self.assertEqual(
                            row["stats"]["armor"],
                            raw.get(str(ARMOR), 0) + raw[str(BONUS)],
                        )
        self.assertEqual(self.catalog.items, original)

    def test_different_input_and_late_mutations(self):
        spec, ident, slot = "warrior-fury", 6447, "off_hand"
        t = self.select(spec, ident, slot)
        for engine, native_id, target in [
            ("paladin", ident, None),
            ("spec", ident + 1, None),
            ("spec", ident, 1),
        ]:
            with self.assertRaises(ValueError):
                checked_row(
                    t, self.catalog, engine, spec, slot, ident, native_id, target=target
                )
        self.catalog.items[ident]["scalingOptions"]["0"]["stats"][str(BONUS)] += 1
        with self.assertRaises(ValueError):
            self.select(spec, ident, slot)
        with self.assertRaises(ValueError):
            checked_row(t, self.catalog, "spec", spec, slot, ident, ident)
