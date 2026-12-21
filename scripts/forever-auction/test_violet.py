from types import SimpleNamespace
import unittest
from unittest.mock import patch

from market_jobs import demos
from native_hand_controls import ORC
import native_violet as v
from variants import Variant


class VioletTests(unittest.TestCase):
    def test_domain_and_hash(self):
        domain = {(spec,v.ROBE,"chest") for spec in demos()} | {(ORC,v.HELM,"head")}
        self.assertEqual(set(v.measurements()),domain)
        v.measurements.cache_clear()
        with patch.object(v,"SHA","bad"):
            with self.assertRaisesRegex(ValueError,"Changed Violet measurements"):
                v.measurements()

    def test_source_and_faction(self):
        for i,zone,npc in [(v.ROBE,"city-of-dalaran",246017),(v.HELM,"uldaman",6907)]:
            book = SimpleNamespace(drops={Variant(i):[dict(location=zone,npcId=npc)]})
            with self.assertRaisesRegex(ValueError,"Unverified .* source"):
                v.bind("warrior-fury","spec",{},None,SimpleNamespace(faction=1),book,dict(item={"id":i}))

    def test_slot_profile_and_item(self):
        for i,slot,spec in ((v.ROBE,"chest","mage-fire"),(v.HELM,"head",ORC)):
            with self.assertRaisesRegex(ValueError,"Unverified Violet or helmet placement"):
                v.project(None,i,"spec",spec,"neck",{"neck":i})
            with self.assertRaisesRegex(ValueError,"Changed Violet or helmet effect"):
                v.project(SimpleNamespace(items={i:{"id":i}}),i,"spec",spec,slot,{slot:i})
            with self.assertRaisesRegex(ValueError,"Unverified Violet or helmet trial"):
                v.checked_row(None,spec,"spec",{slot:i},slot,{},None)
