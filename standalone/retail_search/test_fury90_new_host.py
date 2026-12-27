from dataclasses import replace
from unittest import TestCase

from .fury90_outfits import Outfit, verify_levels
from .fury90_gems import quote
from .fury90_combat import control
from .test_fury90_picker import pick
from .test_fury90_knapsack import GEM, SCROLL
from .fury_slot_combat import Item


class NewHost(TestCase):
    def test_one_command_per_upgraded_slot(self):
        _, owned = control()
        p = replace(
            pick("FINGER_1", 1),
            command="finger1=gildra_candidate,id=1",
            item=Item(1, 1, (0, 0, 0, 0), 0, ()),
        )
        plan = Outfit(
            (p,),
            (),
            quote([SCROLL, replace(GEM, slot=p.slot), replace(GEM, slot="FINGER_2")]),
        )
        self.assertEqual(len(plan.commands), 2)
        self.assertEqual(plan.commands[0], p.command + ",gem_id=240874,enchant_id=7995")
        verify_levels(plan, dict(levels=[100, 292]))
        with self.assertRaises(ValueError):
            verify_levels(plan, dict(levels=[321, 292]))
        current = plan.enhancements.apply(owned, {p.slot: p.item})
        self.assertEqual(current[p.slot].ratings, (36, 5, 0, 0))
        self.assertEqual(
            current["FINGER_2"].ratings[1], owned["FINGER_2"].ratings[1] + 5
        )
