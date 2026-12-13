import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from inventory import FOREVERSIMS
from verify_native_hands import check_slot_build
from auctions import Buyouts
from loot_sources import add_drops
from native_hand_controls import (
    HORDE_HASH,
    PLACEMENT_SLOTS,
    STANDARD_HASH,
    STANDARD_TABLE,
    HORDE_TABLE,
    ORC,
    bind,
    checked_row,
    read_table,
)
from native_loot import preset_can_acquire
from variants import MarketCatalog, Variant


class SlotBuild(unittest.TestCase):
    def test_patch_mismatch_stops_diagnostics_before_any_fights(self):
        with TemporaryDirectory() as root:
            direct, probe = (Path(root) / name for name in ("direct", "probe"))
            for folder in (direct, probe):
                folder.mkdir()
                (folder / "FOREVERSIMS-REVISION").write_text(FOREVERSIMS)
            (direct / "BOOK-REVISION").write_text("a" * 64)
            with self.assertRaises(ValueError):
                check_slot_build(direct, probe)
            (probe / "BOOK-REVISION").write_text("b" * 64)
            with self.assertRaises(ValueError):
                check_slot_build(direct, probe)
            (probe / "BOOK-REVISION").write_text("a" * 64)
            check_slot_build(direct, probe)
            (probe / "EXTRA-REVISION").write_text("c" * 64)
            with self.assertRaises(ValueError):
                check_slot_build(direct, probe)


class HordePlacement(unittest.TestCase):
    def setUp(self):
        self.book = Buyouts([])
        add_drops(self.book, ["uldaman"], 2)
        self.table = read_table(HORDE_TABLE, HORDE_HASH)
        self.gear = dict(self.table["controls"][ORC][2])
        self.profile = {"race": "Human"}
        self.player = SimpleNamespace(
            faction=2,
            catalog=SimpleNamespace(items={i: {} for i in self.gear.values() if i}),
        )
        self.swap = {"slot": "OffHand", "item": {"id": 9401}, "acquisition": "loot"}

    def compare(self, *, target="warrior-fury", engine="spec", swaps=None):
        return bind(
            target,
            engine,
            self.profile,
            {"main_hand": 12584},
            self.player,
            self.book,
            swaps or [self.swap],
        )

    def test_matched_profile_is_faction_specific(self):
        name, p, gear, t = self.compare()
        self.assertEqual(
            (name, p["race"], gear, t), (ORC, "Orc", self.gear, self.table)
        )
        self.assertEqual(self.profile, {"race": "Human"})
        sources = self.book.drops[Variant(9401)]
        self.assertFalse(preset_can_acquire(self.profile, {"id": 9401}, sources))
        self.assertTrue(preset_can_acquire(p, {"id": 9401}, sources))
        self.assertFalse(
            preset_can_acquire(p, {"id": 9401, "factionRestriction": 1}, sources)
        )
        self.assertEqual(
            {(r[1], r[2]) for r in t["placements"]},
            {
                (9400, "ranged"),
                (9401, "main_hand"),
                (9401, "off_hand"),
                (9403, "off_hand"),
            },
        )

    def test_other_race_or_wrong_receipt_cannot_borrow_the_control(self):
        for changed in [
            {"target": "rogue-combat"},
            {"engine": "paladin"},
            {"swaps": [self.swap, self.swap]},
            {"swaps": [self.swap | {"acquisition": "market"}]},
            {"swaps": [self.swap | {"item": {"id": 9401, "enchant": 1}}]},
        ]:
            with self.assertRaises(ValueError):
                self.compare(**changed)
        self.player.faction = 1
        with self.assertRaises(ValueError):
            self.compare()
        self.player.faction = 2
        self.player.catalog.items[16345]["factionRestriction"] = 1
        with self.assertRaises(ValueError):
            self.compare()
        self.player.catalog.items[16345].clear()
        self.book.drops[Variant(9401)][0]["npcId"] = 6908
        with self.assertRaises(ValueError):
            self.compare()

    def test_item_digest_and_table_integrity(self):
        item = {
            "id": 9401,
            "name": "Other",
            "type": 13,
            "handType": 2,
            "weaponType": 9,
            "weaponSpeed": 2.5,
            "scalingOptions": {
                "0": {"weaponDamageMin": 1, "weaponDamageMax": 10, "unroundedDps": 2.2}
            },
        }
        with self.assertRaisesRegex(ValueError, "Unverified native placement"):
            checked_row(
                self.table,
                MarketCatalog([item], []),
                "spec",
                ORC,
                "off_hand",
                9401,
                9401,
            )
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "placements.json"
            for data in (
                None,
                b"{}",
                b"[",
                json.dumps(self.table | {"placements": []}).encode(),
            ):
                if data is not None:
                    file.write_bytes(data)
                with self.assertRaises(ValueError):
                    read_table(file, HORDE_HASH)


class StandardPlacements(unittest.TestCase):
    def setUp(self):
        self.table = read_table(STANDARD_TABLE, STANDARD_HASH)
        self.book = Buyouts([])

    def match(self, spec, ident, slot, reverse=False, extra=None):
        engine, race, items = self.table["controls"][spec]
        gear = dict(reversed(items) if reverse else items)
        return bind(
            spec, engine, {"race": race}, gear, None, self.book,
            [{"item": {"id": ident}, "slot": slot}, *(extra or [])],
        )

    def test_exact_profiles_and_empty_slots_before_comparison(self):
        self.assertEqual(len(self.table["controls"]), 9)
        self.assertEqual(len(self.table["placements"]), 500)
        names = {v: k for k, v in PLACEMENT_SLOTS.items()}
        for spec, ident, slot, _ in self.table["placements"]:
            with self.subTest(spec=spec, ident=ident, slot=slot):
                self.assertEqual(self.match(spec, ident, names[slot])[3], self.table)

    def test_no_extrapolation_to_a_different_state(self):
        for spec, ident, slot in [
            ("druid-balance", 274601, "MainHand"),
            ("rogue-combat", 5196, "OffHand"),
            ("hunter-marksmanship", 17717, "MainHand"),
            ("warrior-fury", 9404, "OffHand"),
        ]:
            with self.assertRaisesRegex(ValueError, "Unverified native placement"):
                self.match(spec, ident, slot)
        case = ("paladin-retribution", 276732, "MainHand")
        with self.assertRaisesRegex(ValueError, "Unexpected native profile"):
            self.match(*case, reverse=True)
        with self.assertRaisesRegex(ValueError, "Unverified native placement"):
            self.match(*case, extra=[{"slot": "Neck", "item": {"id": 1}}])
