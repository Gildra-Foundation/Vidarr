import unittest

from gear_effect_backlog import group, parse

MECHANICS = " MECHANIC_SLEEP Mechanic = 10"
SPELL = """\t{ID: 8, Name: "Sleep",
        Effects: []Effect{
\t\t\t{ID: 15, SpellID: 8, Type: dbcenums.E_APPLY_AURA, Aura: dbcenums.A_MOD_MECHANIC_RESISTANCE, BasePoints: -2.75, Misc: 10},
\t\t}},
"""


class Backlog(unittest.TestCase):
    def test_numeric_fields_and_mapping(self):
        rows = parse(SPELL, MECHANICS, {8})
        self.assertEqual(rows[8], [dict(type="E_APPLY_AURA", aura="A_MOD_MECHANIC_RESISTANCE",
                                        points=-2.75, mechanic="MECHANIC_SLEEP")])
        self.assertEqual(group([{"buffId":8}], rows), "mechanic-aura")
        self.assertEqual(parse(SPELL, MECHANICS, {9}), {})

    def test_no_inferred_aura(self):
        rows = parse(SPELL.replace("Type: dbcenums.E_APPLY_AURA, ", ""), MECHANICS, {8})
        self.assertIsNone(rows[8][0]["type"])
        self.assertEqual(group([{"buffId":8}], rows), "other")
        self.assertEqual(group([{"buffId":8,"onUse":{}}], rows), "on-use")
        self.assertEqual(group([{"buffId":9}], rows), "missing-spell")
        self.assertEqual(group([{"buffId":8}]*2, rows), "multiple")
        self.assertEqual(group([], rows), "no-item-effects")

    def test_malformed_spell_rejected(self):
        for bad in (SPELL+SPELL, SPELL.replace("SpellID: 8", "SpellID: 9"),
                    SPELL.replace("\t\t\t{ID:", "    {ID:")):
            with self.assertRaises(ValueError):
                parse(bad, MECHANICS, {8})


if __name__=="__main__":
    unittest.main()
