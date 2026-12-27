from dataclasses import replace
from unittest import TestCase

from .fury90_gems import BUDGET, Offer, quote
from .fury90_gems_probe import verify
from .fury_slot_combat import Item

GEM = Offer("NECK", "gem", 240874, 240874, (12, 5, 0, 0), 0, 0, (10, 25, None))
SCROLL = Offer("FINGER_1", "enchant", 7995, 243985, (24, 0, 0, 0), 0, 0, (5, 10, 15))


class Gems(TestCase):
    def test_quantity_specific_price_and_commands(self):
        ring = replace(GEM, slot="FINGER_1")
        choice = quote([SCROLL, GEM, ring], spent=BUDGET - 30)
        self.assertEqual(choice.cost, 30)
        self.assertEqual(choice.ratings, (48, 10, 0, 0))
        self.assertEqual(len(choice.commands), 2)
        self.assertTrue(choice.commands[1].endswith("gem_id=240874,enchant_id=7995"))
        with self.assertRaisesRegex(ValueError, "remaining budget"):
            quote([GEM, ring], spent=BUDGET - 24)
        with self.assertRaisesRegex(ValueError, "stock"):
            quote([GEM, ring, replace(GEM, slot="FINGER_2")])

    def test_socket_category_and_changed_host(self):
        diamond = replace(GEM, id=240983, category=698)
        with self.assertRaisesRegex(ValueError, "category"):
            quote([diamond, replace(diamond, id=240982, slot="FINGER_1")])
        for choices, removed in (([GEM, GEM], ()), ([GEM], ["NECK"])):
            with self.assertRaisesRegex(ValueError, "slot"):
                quote(choices, removed)
        owned = {"NECK": Item(273781, 0, (180, 137, 0, 0), 0, ())}
        self.assertEqual(quote([GEM]).apply(owned)["NECK"].ratings, (192, 142, 0, 0))
        self.assertEqual(owned["NECK"].ratings, (180, 137, 0, 0))
        with self.assertRaisesRegex(ValueError, "host"):
            quote([GEM]).apply({"NECK": replace(owned["NECK"], ident=123)})

    def test_detect_hidden_changes_to_stats_and_retained_slots(self):
        host = dict(encoded_item="item", gildra_applied_stats_v1=[0] * 46)
        gear = dict(neck=host, off_hand=dict(enchant=7983))
        stats = [0] * 46
        stats[27:29] = [12, 5]
        socketed = dict(
            gear,
            neck=dict(encoded_item="item,gem_id=240874", gildra_applied_stats_v1=stats),
        )
        verify(gear, socketed, quote([GEM]))
        with self.assertRaises(ValueError):
            verify(gear, dict(socketed, off_hand={}), quote([GEM]))
        stats[45] = 1
        with self.assertRaises(ValueError):
            verify(gear, socketed, quote([GEM]))


class GemProbePages(TestCase):
    def test_exact_host_coverage_and_failure_in_parallel(self):
        from unittest.mock import patch
        from . import fury90_gems_probe as runner

        from concurrent.futures import ThreadPoolExecutor

        pool = self.enterContext(ThreadPoolExecutor(max_workers=2))
        choices = list(range(230))

        with patch.object(
            runner, "probe", side_effect=lambda *args: iter(args[-1])
        ) as probe, patch.object(runner, "verify") as verify:
            runner.check(None, None, None, {}, choices, map_pages=pool.map)
            self.assertEqual(
                sorted(len(call.args[-1]) for call in probe.call_args_list),
                [38, 48, 48, 48, 48],
            )
            self.assertEqual(
                sorted(
                    (call.args for call in verify.call_args_list),
                    key=lambda row: row[1],
                ),
                [({}, i, i) for i in choices],
            )
            probe.side_effect = lambda *args: iter(args[-1][1:])
            with self.assertRaises(ValueError):
                runner.check(None, None, None, {}, choices, map_pages=pool.map)
