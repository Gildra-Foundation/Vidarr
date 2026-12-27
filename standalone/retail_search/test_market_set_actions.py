from unittest import TestCase
from .market_set_actions import matches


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
