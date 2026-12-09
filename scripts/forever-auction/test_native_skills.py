import json
import unittest

from market_jobs import demos
from native_skills import checked_row, decode, ITEMS, measurements, project, TABLE
from variants import MarketCatalog


class SkillControls(unittest.TestCase):
    def test_exact_domain(self):
        rows = measurements()
        self.assertEqual(len(rows),37)
        self.assertEqual(len(json.loads(TABLE.read_bytes())["rows"]),len(rows))
        self.assertEqual({i for _,i,_ in rows},ITEMS)
        self.assertEqual(len({s for s,_,_ in rows}),6)
        self.assertIn(("hunter-marksmanship",280068,"main_hand"),rows)
        self.assertNotIn(("hunter-marksmanship",280068,"off_hand"),rows)
        for record in rows.values():
            self.assertEqual(list(map(len,record)),[64]*4)

    def test_corrupted_measurements(self):
        raw = TABLE.read_bytes()
        for key in (b"native",b"reference",b"catalog",b"rows",b"encounter",b"patch",b"primary"):
            with self.subTest(key=key),self.assertRaises(ValueError):
                decode(raw.replace(key,b"changed"))

    def test_altered_skills_and_hit(self):
        for ident,skill,slot in ((280068,10,"main_hand"),(18505,9,"waist"),(280026,11,"hands")):
            bonus = dict(skill=skill,value=1)
            for values in ([],[bonus,bonus],[bonus|dict(value=2)],[bonus|dict(skill=skill+1)]):
                item = dict(id=ident,scalingOptions={"0":dict(weaponSkills=values)})
                with self.subTest(ident=ident,values=values),self.assertRaisesRegex(ValueError,"skill amount"):
                    project(MarketCatalog([item],[]),ident,"spec","warrior-fury",slot,{slot:ident})
        for ident in (9414,280016,17754,22207):
            for stats in ([0]*40,[1]*40,[0]*24+[1]):
                with self.subTest(ident=ident),self.assertRaisesRegex(ValueError,"percentage or form"):
                    project(MarketCatalog([dict(id=ident,pseudoStats=stats)],[]),ident,"spec","warrior-fury",
                            "legs",{"legs":ident})

    def test_encounter_and_placement(self):
        spec = "hunter-marksmanship"
        encounter = demos()[spec]["encounter"]
        catalog = MarketCatalog([dict(id=280068)],[])
        for target,slot,message in ((encounter | dict(duration=121),"main_hand","encounter"),
                                    (encounter,"off_hand","placement"),(encounter,"main_hand","placement")):
            with self.subTest(slot=slot),self.assertRaisesRegex(ValueError,message):
                checked_row(catalog,spec,"spec",{slot:280068},slot,{},target)
