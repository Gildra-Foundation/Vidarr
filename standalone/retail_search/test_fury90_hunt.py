from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import fury90_hunt as hunt
from .fury90_combat import control
from .fury90_inputs import Placement, Item
from .fury90_outfits import Outfit


class HuntTests(TestCase):
    def setUp(self):
        _, self.owned = control()
        self.item = Item(245829, 62, (0, 0, 0, 0), 0, ())
        with patch.object(hunt, "source", return_value=self.item):
            self.policy = hunt.Hunt(None)

    def deck(self, slot):
        return Placement(
            f"TRINKET_{slot}",
            "key",
            f"trinket{slot}" + hunt.DECK,
            220,
            ((20, 1),),
            dict(itemId=245829),
            None,
        )

    def test_retains_other_trinket_and_activates_only_one_deck(self):
        for slot in (1, 2):
            plan = Outfit((self.deck(slot),), ())
            data = self.policy.inputs(plan, self.owned).split()
            self.assertEqual(len(data), 35)
            self.assertEqual(data[31:], ["245829", "220", "13669", str(slot)])
            self.assertEqual(data[23], "318" if slot == 1 else "0")
            self.assertEqual(data[29], "0" if slot == 1 else "321")
            self.assertIsNone(plan.inputs(self.owned))
            self.assertIsNone(self.policy.inputs(plan, {}))

    def test_wrong_level_bonus_slot_or_unresolved_companion(self):
        p = self.deck(1)
        for q in (
            replace(p, level=24),
            replace(p, command=p.command.split(",bonus_id")[0]),
            replace(p, slot="TRINKET_2"),
            replace(p, equip=dict(itemId=245855)),
            replace(p, item=self.item),
        ):
            self.assertIsNone(self.policy.inputs(Outfit((q,), ()), self.owned))
        for q in (
            self.deck(2),
            replace(p, slot="HEAD"),
            replace(p, slot="OFF_HAND", item=self.item),
        ):
            self.assertIsNone(self.policy.inputs(Outfit((p, q), ()), self.owned))

    def test_metadata_requires_exact_handler_and_applied_strength(self):
        item = dict(
            id=245829,
            ilevel=220,
            set_id=0,
            gildra_no_item_effects=False,
            gildra_item_spells_v1=[1245050, 1, 0, -1, -1],
            gildra_item_handlers_v1=[1252457, 0, 0, 0],
            gildra_applied_stats_v1=[62] + [0] * 45,
        )
        hunt.validate(item)
        for change in (
            dict(gildra_applied_stats_v1=[61] + [0] * 45),
            dict(ilevel=24),
            dict(gildra_item_handlers_v1=[]),
            dict(gildra_item_spells_v1=[1245054, 1, 0, -1, -1]),
        ):
            with self.assertRaises(ValueError):
                hunt.validate({**item, **change})
