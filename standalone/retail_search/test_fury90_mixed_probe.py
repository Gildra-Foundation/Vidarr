from dataclasses import replace
from unittest import TestCase

from .fury90_gems import Offer
from .fury90_mixed_probe import Host, controls, purchases, request
from .fury90_mixed_rules import Rule, compare

GEM = Offer("FINGER_2", "gem", 240874, 240874, (12, 5, 0, 0), 0, 0, (10, 20, 30))
ENCHANT = Offer("FINGER_2", "enchant", 6554, 199954, (0, 3, 0, 0), 0, 0, (15, 35, None))
HOST = Host(
    "FINGER_2",
    "variant",
    240947,
    100,
    "finger2=gildra_candidate,id=240947,source=local,drop_level=90",
    (GEM, ENCHANT),
)
KEY = ("eu", 1, HOST.slot, HOST.key)
ITEM = dict(
    id=HOST.item,
    ilevel=100,
    socket_bonus_id=0,
    gildra_no_item_effects=True,
    socket_colors=[7, 0, 0],
    item_class=4,
    item_subclass=0,
    inventory_type=11,
)
RULE = Rule("enchant", 10, 120, ((4, 1 << 11, 31),))
GEM_RULE = Rule("gem", 80, 0, ())


class Permissions(TestCase):
    def test_native_target_bounds_and_masks(self):
        for level in [10, 100, 120]:
            self.assertTrue(RULE.applies(dict(ITEM, ilevel=level)))
        for patch in [
            dict(ilevel=9),
            dict(ilevel=121),
            dict(item_class=2),
            dict(inventory_type=2),
            dict(item_subclass=5),
        ]:
            self.assertFalse(RULE.applies(dict(ITEM, **patch)))
        self.assertTrue(GEM_RULE.applies(ITEM))
        self.assertFalse(GEM_RULE.applies(dict(ITEM, ilevel=79)))
        self.assertFalse(GEM_RULE.applies(dict(ITEM, socket_colors=[0, 0, 0])))

    def test_missing_and_spurious_permissions_are_distinct(self):
        key2 = ("eu", 2, HOST.slot, "version")
        hosts = {KEY: HOST, key2: replace(HOST, choices=(GEM,))}
        items = {KEY: dict(ITEM, socket_colors=[0, 0, 0]), key2: ITEM}
        native = {("gem", GEM.id): GEM_RULE, ("enchant", ENCHANT.id): RULE}
        bad, miss = list(compare(hosts, items, native))
        self.assertEqual((bad["invalid"], bad["omitted"]), ("gem-240874", ""))
        self.assertEqual((miss["invalid"], miss["omitted"]), ("", "enchant-6554"))


class Probe(TestCase):
    def test_lowest_examples_preserve_raw_commands_and_distinguish_new_variants(self):
        second = replace(
            HOST, key="version", level=90, command=HOST.command.replace("90", "80")
        )
        result = controls(
            {
                KEY: HOST,
                ("eu", 2, HOST.slot, HOST.key): HOST,
                ("eu", 3, HOST.slot, second.key): second,
            }
        )
        self.assertEqual(set(result), {HOST.command, second.command})
        self.assertEqual(len(result[HOST.command]), 1)
        self.assertEqual(len(result[second.command]), 3)
        self.assertEqual(result[second.command][ENCHANT.key,][2], "lowest")

    def test_joint_and_separate_stat_effects_for_every_selected_host(self):
        record = dict(
            snapshot="eu",
            realm=1,
            parts=[["FINGER_2", "variant", 1, 100]],
            commands=[request(HOST, HOST.choices), "neck=,id=22,gem_id=240874"],
            enhancements=[GEM.key, ENCHANT.key, ("NECK", "gem", 240874, 240874)],
        )
        result = purchases({KEY: HOST}, [record, record])
        self.assertEqual(len(result[HOST.command]), 3)
        for patch in [
            dict(commands=[]),
            dict(enhancements=[GEM.key, GEM.key]),
            dict(enhancements=[("NECK", "gem", 240874, 240874)]),
            dict(enhancements=[("FINGER_2", "enchant", 7994, 243984)]),
        ]:
            with self.assertRaises(ValueError):
                purchases({KEY: HOST}, [dict(record, **patch)])
