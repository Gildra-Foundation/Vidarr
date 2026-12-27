"""Contract checks for the level-81 auction resolver and native receipt format."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from . import fury_allocations
from .fury81_allocations import encoded_item, resolve
from .fury81_probe import command
from .test_fury90_allocations import answer


class ThaneAllocations(unittest.TestCase):
    def setUp(self):
        self.change = dict(
            slot="chest",
            itemId=42,
            bonusIds=[9, 2, 7],
            modifiers=[
                dict(type=t, value=n)
                for t, n in [(28, 52), (9, 79), (29, 32), (30, 40)]
            ],
        )

    def test_receipt_sort_never_changes_original_input(self):
        self.assertEqual(
            encoded_item(self.change, {2}),
            "gildra_candidate,id=42,bonus_id=7/9/2,source=local,drop_level=79,crafted_stats=32/40,content_tuning=52",
        )
        self.assertTrue(command(self.change, "chest").endswith("bonus_id=9/2/7"))
        self.assertNotIn(
            "drop_level", encoded_item(dict(self.change, modifiers=[]), set())
        )

    def test_explicit_actor_level_and_trinket_identity_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "m54").mkdir()
            (root / "m54/levels3.db").write_text("b 2 52 1 0 0 0\n")
            with patch.object(
                fury_allocations,
                "digest",
                side_effect=lambda p: fury_allocations.TABLES[str(p.relative_to(root))],
            ), patch.object(fury_allocations.subprocess, "run") as run:
                line = answer().replace("slayer", "thane")
                run.return_value.stdout = (
                    line
                    + "\n"
                    + line.replace("thane 0", "thane 1")
                    + "\n72 thane 2 fallback UnknownTuning\n"
                )
                _, results = resolve(
                    root,
                    [self.change, dict(self.change, slot="trinket1"), self.change],
                    Path("exe"),
                )
                self.assertEqual(run.call_args.args[0][1:3], ["--player-level", "81"])
                self.assertEqual(
                    results[0]["encoded_item"], encoded_item(self.change, {2})
                )
                self.assertEqual(results[1:], [None, None])

    def test_receipt_must_retain_all_actor_fields_and_native_effects(self):
        from .fury81_allocation_audit import verify

        line = answer().replace("slayer", "thane")
        item = fury_allocations.decode(line, 0, self.change, "thane")
        item.update(
            name="gildra_candidate", encoded_item=encoded_item(self.change, set())
        )
        row = dict(change=self.change, item=item)
        self.assertEqual(verify(self.change, row, row, line, 0)["route"], "static")
        for field in ("encoded_item", "gildra_applied_stats_v1", "socket_colors"):
            changed = dict(row, item=dict(item, **{field: None}))
            with self.assertRaisesRegex(ValueError, "native mismatch"):
                verify(self.change, row, changed, line, 0)
        spells = [555, 1, 0, -1, -1]
        effect = dict(
            row,
            item=dict(
                item,
                gildra_no_item_effects=False,
                gildra_item_spells_v1=spells,
                gildra_item_handlers_v1=[555, 2, 3, 4],
            ),
        )
        wire = line + " " + " ".join(map(str, spells))
        self.assertEqual(
            verify(self.change, effect, effect, wire, 0)["route"], "effects"
        )
        with self.assertRaisesRegex(ValueError, "incomplete fallback"):
            verify(
                self.change,
                effect,
                dict(row, item=dict(effect["item"], gildra_item_handlers_v1=[])),
                wire,
                0,
            )
