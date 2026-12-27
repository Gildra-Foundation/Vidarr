from unittest import TestCase

from .fury90_passive_proof import EXPECTED, disabled, normalize


class TestIntervention(TestCase):
    def test_only_exact_links(self):
        records = "".join(
            f"  {{ 123456, {spell}, {ident},   0,   {trigger},    0,      -1,      -1 }},\n"
            for ident, (spell, trigger, *_) in EXPECTED.items()
        )
        other = "  { 212119, 336126, 245752,   0,   0,    0,      -1,      -1 },\n"
        result = disabled(records + other)
        self.assertEqual(len(result), len(records + other))
        self.assertTrue(result.endswith(other))
        self.assertEqual(result.count("123456,      0,"), 12)
        for faulty in [
            records + records,
            records.replace("226221", "336126", 1),
            records.replace("245751", "245753"),
        ]:
            with self.assertRaises(ValueError):
                disabled(faulty)

    def test_ignore_only_changed_metadata(self):
        def actor(on):
            trinket = dict(
                id=245751,
                gildra_no_item_effects=not on,
                gildra_applied_stats_v1=[0] * 46,
            )
            if on:
                trinket.update(
                    gildra_item_spells_v1=EXPECTED[245751], gildra_item_handlers_v1=[]
                )
            return dict(
                gear={"trinket1": trinket},
                stats=[1],
                buffs=[2],
                collected_data=dict(buffed_stats=[3], action_sequence=[4], dps=[5]),
            )

        def check(a, off):
            return normalize(a, "trinket1", 245751, off)

        baseline = check(actor(True), False)
        self.assertEqual(baseline, check(actor(False), True))
        changed = actor(False)
        changed["gear"]["trinket1"]["gildra_applied_stats_v1"][0] = 1
        self.assertNotEqual(baseline, check(changed, True))
        with self.assertRaises(ValueError):
            check(actor(True), True)
        changed = actor(True)
        changed["gear"]["trinket1"]["gildra_item_handlers_v1"] = [336126]
        with self.assertRaises(ValueError):
            check(changed, False)
