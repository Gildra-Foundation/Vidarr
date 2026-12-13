from copy import deepcopy
import unittest

from market_jobs import validate
from owned_items import inventory
from player_gear import PlayerGear
import test_market_search


class PersonalBank(unittest.TestCase):
    def setUp(self):
        case=test_market_search.Picker()
        case.setUp()
        p=case.p["raid"]["parties"][0]["players"][0]
        p["name"]="Control Test"
        self.catalog=case.catalog
        self.catalog.items[2]["randomSuffixOptions"]=[77]
        self.catalog.suffixes[77]={"id":77}
        self.player=PlayerGear(case.p,self.catalog)
        item=dict(id=3,enchant=22,randomSuffix=0,bag=0,slot=1)
        self.data=dict(format="wowarcana-bank-v1",edition="forever",level=60,name=p["name"],realm="Example",
                       equipped=deepcopy(p["equipment"]["items"]),confirmed=True,bags=[item],
                       bank=[item|dict(bag=6),dict(id=2,enchant=0,randomSuffix=77,bag=14,slot=2)])

    def test_exact_copies_and_no_stored_container_coordinates(self):
        rows=[dict(id=3,enchant=22),dict(id=3,enchant=22),dict(id=2,randomSuffix=77)]
        self.assertEqual(inventory(self.data,self.player),(rows,0))
        job=validate(dict(profile=self.player.request,source="loot",mode="full",slots=[10],locations=["uldaman"],
                          inventory=self.data),self.catalog,{})
        self.assertEqual(job["owned"],rows)
        self.assertTrue(job["bankImport"])
        self.assertFalse(job["manualBags"])
        self.assertNotIn("inventory",job)
        self.assertNotIn("realm",job)
        self.assertEqual(inventory(self.data|dict(bags=[],bank=[]),self.player),([],0))

    def test_identity_consent_and_all_equipped_fields(self):
        for diff in (dict(edition="retail"),dict(format="unknown"),dict(name="Control"),dict(level=59),
                     dict(confirmed=1),dict(confirmed=False),dict(realm=""),dict(realm="\n"),dict(server="Other"),
                     dict(equipped=self.data["equipped"][:-1]),dict(equipped=[{}]*17)):
            with self.subTest(diff=diff), self.assertRaises(ValueError):
                inventory(self.data|diff,self.player)
        for diff in (dict(enchant=0),dict(randomSuffix=77),dict(id=3),dict(enchant=True)):
            data=deepcopy(self.data)
            data["equipped"][10].update(diff)
            with self.assertRaises(ValueError):
                inventory(data,self.player)
        self.player.player["realm"]="Other"
        with self.assertRaises(ValueError):
            inventory(self.data,self.player)

    def test_cannot_invent_positions_or_downgrade_unknown_properties(self):
        item=self.data["bank"][0]
        for diff in (dict(bag=0),dict(bag=5),dict(bag=15),dict(slot=True),dict(slot=0),dict(slot=513),
                     dict(randomSuffix=-1),dict(id=True),dict(extra=1),dict(enchant=None)):
            with self.subTest(diff=diff), self.assertRaises(ValueError):
                inventory(self.data|dict(bank=[item|diff]),self.player)
        for diff in (dict(bags=[item]),dict(bank=[item,item|dict(id=2)]),dict(bank=[item]*513),
                     dict(bank={}),dict(bags=[None])):
            with self.assertRaises(ValueError):
                inventory(self.data|diff,self.player)
        self.assertEqual(inventory(self.data|dict(bags=[],bank=[item|dict(randomSuffix=77)]),self.player),([],1))
