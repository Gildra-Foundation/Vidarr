from copy import deepcopy
from unittest import TestCase

from .fury90_incoming import incoming, verify


def receipt():
    gem = dict(
        slots=["finger2"],
        kind="gem",
        id=240874,
        item=240874,
        ratings=[12, 5, 0, 0],
        strength=0,
        category=0,
        units=[10, 25, None],
    )
    change = dict(itemId=240947, bonusIds=[9, 8], modifiers=[dict(type=9, value=90)])
    part = dict(slot="FINGER_2", auction=10, price=4, change=change, enhancements=[gem])
    return dict(cost=4, total=14, parts=[part])


class Incoming(TestCase):
    def test_exact_host_preserves_raw_bonus_order_and_drop(self):
        bare, enhanced, _ = incoming(receipt())
        self.assertEqual(
            bare,
            (
                "finger2=gildra_candidate,id=240947,source=local,drop_level=90,bonus_id=9/8",
            ),
        )
        self.assertEqual(enhanced, (bare[0] + ",gem_id=240874",))

    def test_reject_different_host_or_cost(self):
        control = receipt()
        with self.assertRaisesRegex(ValueError, "price"):
            incoming(dict(control, total=13))
        control["parts"][0]["slot"] = "FINGER_1"
        with self.assertRaisesRegex(ValueError, "target"):
            incoming(control)

    def test_native_may_reorder_options_and_omit_empty_host_certificate(self):
        choice = incoming(receipt())[2]
        item = dict(
            encoded_item="ring,id=240947,source=local",
            gildra_applied_stats_v1=[0] * 46,
            gildra_crafted_symmetry_v1=[40, 36],
        )
        base = dict(finger2=item, neck={"id": 13})
        actual = deepcopy(base)
        ring = actual["finger2"]
        ring.pop("gildra_crafted_symmetry_v1")
        ring["encoded_item"] = "ring,id=240947,gem_id=240874,source=local"
        ring["gildra_applied_stats_v1"][27:29] = [12, 5]
        verify(base, actual, choice)
        ring["gildra_applied_stats_v1"][45] = 1
        with self.assertRaisesRegex(ValueError, "equipment"):
            verify(base, actual, choice)
        ring["encoded_item"] += ",enchant_id=7995"
        with self.assertRaisesRegex(ValueError, "enhancement"):
            verify(base, actual, choice)

    def test_legacy_suffix_requires_bound_certificate_and_full_stat_match(self):
        plan = receipt()
        plan["parts"][0]["enhancements"][0].update(
            kind="enchant", id=6548, item=199953, ratings=[3, 0, 0, 0]
        )
        choice = incoming(plan)[2]
        item = dict(
            encoded_item="ring,id=115994,bonus_id=123",
            gildra_applied_stats_v1=[0] * 46,
            gildra_scaling_inputs_v1=[0, 0, 0, 90],
            gildra_suffix_program_v1=[
                123,
                2,
                36,
                3761,
                0,
                0,
                0,
                2,
                49,
                3076,
                0,
                0,
                1,
                5,
                13156,
                0,
                0,
                0,
                2,
            ],
        )
        actual = deepcopy(item)
        actual.pop("gildra_scaling_inputs_v1")
        actual.pop("gildra_suffix_program_v1")
        actual["encoded_item"] += ",enchant_id=6548"
        actual["gildra_applied_stats_v1"][27] = 3
        verify({"finger2": item}, {"finger2": actual}, choice)
        item["gildra_suffix_program_v1"][0] += 1
        with self.assertRaisesRegex(ValueError, "suffix certificate"):
            verify({"finger2": item}, {"finger2": actual}, choice)
