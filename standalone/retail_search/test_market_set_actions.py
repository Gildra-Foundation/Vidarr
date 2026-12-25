from unittest import TestCase
from .market_set_actions import matches
from .market_action_report import expected


class ActionTerms(TestCase):
    def test_require_matching_class_and_mask_word(self):
        effect = {f"EffectSpellClassMask_{i}": "0" for i in range(4)}
        effect["EffectSpellClassMask_1"] = "65536"
        target = {f"SpellClassMask_{i}": "0" for i in range(4)}
        target.update(SpellClassSet="10", SpellClassMask_0="65536")
        source = {"SpellClassSet": "10"}
        self.assertFalse(matches(effect, source, target))
        target["SpellClassMask_1"] = "81920"
        self.assertTrue(matches(effect, source, target))
        target["SpellClassSet"] = "5"
        self.assertFalse(matches(effect, source, target))

    def test_generic_and_payload_effects_do_not_leak_into_utility(self):
        self.assertEqual(expected([21975, 143395]), (130, 1.0, 1.0, 1.0, 1.0, 75))
        self.assertEqual(
            expected([46832, 70847, 58000]), (100, 1.05, 1.04, 1.04 * 1.10, 1.1, 90)
        )
