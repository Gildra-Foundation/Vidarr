import json
import unittest

from calibrate import digest
from export_utility import ADDITIONAL_AURAS, passive
from market_jobs import demos
from native_utility import ADDITIONAL, ENCOUNTER, SPELLS, TABLE, decode, measurements, project
from variants import MarketCatalog


class UtilityControls(unittest.TestCase):
    def test_exact_domain(self):
        rows = measurements()
        self.assertEqual(len(rows), len(json.loads(TABLE.read_bytes())["rows"]))
        self.assertEqual({i for _,i,_ in rows}, set(SPELLS))
        self.assertEqual({spec for spec,_,_ in rows},set(demos()))
        self.assertNotIn(("rogue-combat",10837,"main_hand"),rows)
        self.assertIn(("hunter-marksmanship",10837,"main_hand"),rows)
        self.assertNotIn(14024,SPELLS)
        for record in rows.values():
            self.assertEqual(len(record),4)
            for value in record:
                self.assertRegex(value,r"^[0-9a-f]{64}$")

    def test_additional_passives_require_exact_spell_and_ordered_effects(self):
        self.assertEqual(ADDITIONAL.keys(), ADDITIONAL_AURAS.keys())
        for ident, spell in ADDITIONAL.items():
            kind = "E_APPLY_AREA_AURA_PARTY" if ident==6323 else "E_APPLY_AURA"
            rows = [dict(type=kind,aura=k,points=v) for k,v in ADDITIONAL_AURAS[ident]]
            effect = dict(id=spell,onUse=False,rows=rows)
            self.assertTrue(passive(ident,effect,"other"))
            self.assertFalse(passive(ident,effect,"mechanic-aura"))
            for patch in (dict(id=spell+1),dict(onUse=True),dict(rows=[]),dict(rows=rows+rows),
                          dict(rows=[rows[0]|{"points":9}]),dict(rows=[rows[0]|{"type":"E_SCHOOL_DAMAGE"}])):
                with self.subTest(ident=ident,patch=patch):
                    self.assertFalse(passive(ident,effect|patch,"other"))
        self.assertFalse(passive(273839,dict(id=1292670,onUse=False,rows=[
            dict(type="E_APPLY_AURA",aura="A_DAMAGE_SHIELD",points=2)]),"other"))

    def test_encounter_is_pinned(self):
        for profile in demos().values():
            encounter = profile["encounter"]
            self.assertEqual(digest(encounter),ENCOUNTER)
            self.assertNotEqual(digest(encounter | {"duration":121}),ENCOUNTER)

    def test_corrupted_measurements(self):
        raw = TABLE.read_bytes()
        for key in (b"native",b"reference",b"catalog",b"rows",b"encounter"):
            with self.subTest(key=key),self.assertRaises(ValueError):
                decode(raw.replace(key,b"changed"))

    def test_proc_and_other_unreviewed_effects_declined(self):
        passive = {"buffId":1292150}
        for effects in ([], [passive,passive], [{"buffId":1292149}], [passive|{"onUse":{}}],
                        [passive|{"proc":{"ppm":2}}], [passive|{"effectDurationMs":12000}]):
            catalog = MarketCatalog([dict(id=3748,itemEffects=effects)],[])
            with self.subTest(effects=effects), self.assertRaisesRegex(ValueError,"Unreviewed utility effect"):
                project(catalog,3748,"spec","mage-fire","shoulders",{"shoulders":3748})
