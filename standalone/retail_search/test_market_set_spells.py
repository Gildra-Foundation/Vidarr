from unittest import TestCase
from .market_set_projection import STATS, verify
from .market_set_spells import classify, thresholds


class SetSpells(TestCase):
    def test_partial_rating_does_not_apply_to_every_action(self):
        effect = dict(
            DifficultyID="0",
            Effect="6",
            EffectAura="189",
            EffectMiscValue_0="131072",
            EffectMiscValue_1="0",
            EffectTriggerSpell="0",
            ImplicitTarget_0="1",
            ImplicitTarget_1="0",
            ScalingClass="-1",
            Coefficient="0.5",
            EffectRealPointsPerLevel="0",
            Variance="0",
            EffectAuraPeriod="0",
        )
        record = {
            "SpellMisc": [dict(DifficultyID="0", Attributes_0="192")],
            "SpellEffect": [effect],
        }
        self.assertEqual(classify(41730, record), "MeleeHaste")
        effect["EffectMiscValue_0"] = "917504"
        self.assertEqual(classify(41730, record), "Haste")
        effect["EffectTriggerSpell"] = "9"
        self.assertEqual(classify(41730, record), "Proc")
        effect["DifficultyID"] = "2"
        with self.assertRaises(ValueError):
            classify(41730, record)

    def test_pvp_requires_evidence(self):
        record = {
            "SpellMisc": [dict(DifficultyID="0")],
            "SpellEffect": [dict(DifficultyID="0")],
            "Spell": [dict(Description_lang="")],
        }
        with self.assertRaises(ValueError):
            classify(365043, record)

    def test_unknown_terms_remain_visible_next_to_stats(self):
        row = {"setId": 1, "gained": [1, 2]}
        table = {(1, 1): ("Strength", "4.25"), (1, 2): ("Other", "")}
        line = "1 0 1 4.25" + " 0" * (len(STATS) - 1)
        self.assertEqual(verify(row, line, table), [1, 0, 1])
        for bad in (
            line.replace("4.25", "nan"),
            line.replace("1 0 1", "1 0 0"),
            line + " 0",
        ):
            with self.assertRaises(ValueError):
                verify(row, bad, table)

    def test_market_thresholds(self):
        self.assertEqual(len(thresholds()), 112)
