from copy import deepcopy
import unittest

from verify_skeleton import BOOK, SAMPLES, SECONDS, SWINGS, check_actions


class SkeletonTest(unittest.TestCase):
    def setUp(self):
        damage = 13.4*SAMPLES*SECONDS
        self.owner = {"Slice and Dice":[900,0,0]}
        self.actions = self.owner | {"Summon Skeleton":[SAMPLES,0,0],
                                    "Summoned Skeleton - Melee":[SWINGS,19900,damage]}
        self.events = dict(actions=[dict(id={"RawId":{"ItemId":BOOK}}, targets=[dict(casts=SAMPLES)])],
                           skeletonDps=13.4, skeleton=[dict(id={"RawId":{"OtherId":3},"tag":14},
                           is_melee=True,targets=[dict(casts=SWINGS,hits=10700,glances=9200,dodges=1500,
                                                       misses=1850,damage=damage)])])

    def test_expiration_swing_and_owner_isolation(self):
        check_actions(self.actions,self.owner,self.events,13.4,True)
        for label,idx,value in [("Summon Skeleton",0,751),("Summoned Skeleton - Melee",0,30*SAMPLES),
                                ("Summoned Skeleton - Melee",1,15000),("Summoned Skeleton - Melee",2,123),
                                ("Slice and Dice",0,901)]:
            changed = deepcopy(self.actions)
            changed[label][idx] = value
            with self.subTest(label=label,idx=idx), self.assertRaises(ValueError):
                check_actions(changed,self.owner,self.events,13.4,True)

    def test_wrong_target_or_crit(self):
        for mutation in [dict(unit_index=1),dict(crits=1),dict(damage=0)]:
            bad = deepcopy(self.events)
            bad["skeleton"][0]["targets"][0].update(mutation)
            with self.assertRaises(ValueError):
                check_actions(self.actions,self.owner,bad,13.4,True)

    def test_no_activation(self):
        idle = self.events
        idle["actions"][0]["targets"]=[{}]
        idle.update(skeleton=[],skeletonDps=0)
        check_actions(self.owner,self.owner,idle,0,False)
        with self.assertRaises(ValueError):
            check_actions(self.actions,self.owner,idle,0,False)
