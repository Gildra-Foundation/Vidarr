import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from .fury90_fast import merge, crosscheck


class StaticIntake(unittest.TestCase):
    def setUp(self):
        self.items = [dict(itemId=n) for n in (12, 56, 89)]
        self.static = [
            dict(id=q["itemId"], gildra_no_item_effects=True) for q in self.items
        ]
        self.native = dict(
            change=self.items[1],
            item=dict(id=56, gildra_no_item_effects=False, gildra_item_spells_v1=[33]),
        )
        self.static[1] = None

    def test_fill_only_gaps(self):
        rows = list(merge(self.items, self.static, [self.native]))
        self.assertEqual(rows[1], self.native)
        self.assertEqual([x["change"] for x in rows], self.items)
        self.assertEqual([x["item"]["id"] for x in rows], [12, 56, 89])
        for probes in (
            [],
            [self.native, self.native],
            [dict(self.native, change=self.items[0])],
            [dict(self.native, item=dict(id=57))],
        ):
            with self.assertRaises(ValueError):
                list(merge(self.items, self.static, probes))

    def test_dynamic_data_must_be_probed(self):
        for edit in (
            dict(gildra_no_item_effects=False),
            dict(gildra_item_handlers_v1=["x"]),
            dict(gildra_item_spells_v1=[1]),
        ):
            with self.assertRaises(ValueError):
                list(
                    merge(
                        self.items,
                        [self.static[0] | edit, *self.static[1:]],
                        [self.native],
                    )
                )

    def test_crosscheck_detects_lost_effect_and_wrong_weapon(self):
        with TemporaryDirectory() as d:
            native = Path(d) / "original"
            replay = Path(d) / "new"
            rows = list(merge(self.items, self.static, [self.native]))

            def save(path):
                path.write_text("".join(json.dumps(r) + "\n" for r in rows))

            save(native)
            save(replay)
            with patch(
                "retail_search.fury90_fast.METADATA",
                sha256(native.read_bytes()).hexdigest(),
            ):
                self.assertEqual(crosscheck(native, replay)[0], 3)
                rows[0]["item"]["gildra_weapon"] = dict(dps=10)
                save(replay)
                with self.assertRaises(ValueError):
                    crosscheck(native, replay)
                del rows[0]["item"]["gildra_weapon"]
                rows[1]["item"]["gildra_item_spells_v1"] = []
                save(replay)
                with self.assertRaises(ValueError):
                    crosscheck(native, replay)
