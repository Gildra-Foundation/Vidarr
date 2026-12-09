from types import SimpleNamespace
import unittest

from native_hand_controls import ORC
from native_shields import bind, checked_row, project, RECORDS
from variants import Variant


class ShieldDrops(unittest.TestCase):
    def test_source_and_faction(self):
        player = SimpleNamespace(faction=1)
        change = dict(slot="OffHand",item={"id":9404})
        book = SimpleNamespace(drops={Variant(9404):[dict(location="uldaman",npcId=6908)]})
        with self.assertRaisesRegex(ValueError,"Unverified Horde source"):
            bind("warrior-fury","spec",{},None,player,book,change)
        player.faction = 2
        book.drops[Variant(9404)][0]["npcId"] = 6906
        with self.assertRaisesRegex(ValueError,"Unverified shield source"):
            bind("warrior-fury","spec",{},None,player,book,change)

    def test_profile_and_gear(self):
        self.assertEqual(set(RECORDS),{5443,9404})
        for i,spec in ((5443,"warrior-fury"),(9404,ORC)):
            equipment = {"off_hand":i}
            with self.assertRaisesRegex(ValueError,"Unverified shield trial"):
                checked_row(None,spec,"spec",equipment,"off_hand",{},None)
            with self.assertRaisesRegex(ValueError,"Unverified shield placement"):
                project(None,i,"spec",spec,"main_hand",equipment)
            with self.assertRaisesRegex(ValueError,"Changed shield effect"):
                project(SimpleNamespace(items={i:{"id":i}}),i,"spec",spec,"off_hand",equipment)

    def test_pool_suites_are_independent(self):
        from verify_shield_replay import TARGETS
        from verify_shield_swaps import CASES
        self.assertEqual(set(TARGETS),{"scarlet-monastery","stratholme","the-drowned-city","maraudon"})
        self.assertEqual(set(CASES),{"olaf","buckler"})
