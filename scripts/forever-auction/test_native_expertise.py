import json
import unittest

from market_jobs import demos
from native_hand_controls import EXPERTISE_HASH, EXPERTISE_TABLE, expertise_table, read_table


class ExpertiseTests(unittest.TestCase):
    def test_exact_domain(self):
        rows = read_table(EXPERTISE_TABLE,EXPERTISE_HASH)["rows"]
        self.assertEqual([(r["spec"],r["id"],r["rating"]) for r in rows],
                         [("hunter-marksmanship",13163,10),("hunter-marksmanship",280059,20)])
        for row in rows:
            self.assertEqual((row["starts"],row["attempts"]),(750,0))
            self.assertEqual(row["after"],row["restored"])

    def test_unmeasured_contexts(self):
        spec = "hunter-marksmanship"
        target = demos()[spec]["encounter"]
        for name,ident,encounter in (("druid-balance",280059,target),("warrior-fury",13163,target),
                                     ("paladin-retribution",13163,target),(spec,18392,target),
                                     (spec,13163,target | dict(duration=121))):
            with self.subTest(name=name,ident=ident),self.assertRaisesRegex(ValueError,"placement"):
                expertise_table({},name,dict(id=ident),encounter)

    def test_item_and_table_integrity(self):
        spec = "hunter-marksmanship"
        for row in json.loads(EXPERTISE_TABLE.read_bytes())["rows"]:
            with self.assertRaisesRegex(ValueError,"control"):
                expertise_table({},spec,dict(id=row["id"]),demos()[spec]["encounter"])
        with self.assertRaisesRegex(ValueError,"Invalid native placement"):
            read_table(EXPERTISE_TABLE,"0"*64)
