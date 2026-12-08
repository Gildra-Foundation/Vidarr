import unittest

from review_missing_rates import observations


class MissingRates(unittest.TestCase):
    def setUp(self):
        self.target=dict(npcId=6906,boss="Baelog",friendly=["alliance"])
        self.route=dict(npc=6906,name="Baelog",friendly=["alliance"],type="Drop",
                        group={"href":"/forever/dungeons/uldaman"})
        self.sample=dict(by="neverff",seen=315,trials=766)

    def rates(self,samples,**changes):
        doc=dict(drops=[],zones=[],more=[dict(self.route|changes,samples=samples)])
        return observations(doc,"uldaman",self.target)

    def test_exact_origin_and_repeated_values(self):
        self.assertEqual(self.rates([self.sample]*2),{"neverff":[315,766]})
        for mismatch in (dict(npc=0),dict(name="Wrong"),dict(group={"href":"/forever/dungeons/other"}),
                         dict(friendly=[]),dict(type="Quest")):
            self.assertEqual(self.rates([self.sample],**mismatch),{})
        self.assertEqual(self.rates([self.sample|dict(by="wowhead")]),{})
        self.assertEqual(self.rates([self.sample|dict(by="recorder",seen=1,trials=3)]),{"recorder":[1,3]})

    def test_malformed_or_conflicting_samples(self):
        for diff in (dict(seen=0),dict(seen=900),dict(trials=-1),dict(seen=True),dict(seen=1.5)):
            with self.assertRaises(ValueError):
                self.rates([self.sample|diff])
        with self.assertRaises(ValueError):
            self.rates([self.sample,self.sample|dict(seen=314)])
