import copy
import unittest
from reference_calibrate import perturb


class PerSlotRawStat(unittest.TestCase):
    def test_existing_character_bonuses_and_duplicate_items(self):
        player = {"bonusStats":{"stats":[3],"pseudoStats":[7]}, "equipment":{"items":[{"id":42},{"id":42},{}]}}
        request = {"raid":{"parties":[{"players":[player]}]}}
        original = copy.deepcopy(request)
        def player_of(value):
            return value["raid"]["parties"][0]["players"][0]
        bonus = player_of(perturb(request,0,4))
        self.assertEqual(bonus["bonusStats"]["stats"][0],7)
        self.assertEqual(bonus["bonusStats"]["pseudoStats"],[7])
        trial = player_of(perturb(request,2,14,1))
        self.assertEqual(trial["equipment"]["items"][0],{"id":42})
        self.assertEqual(trial["equipment"]["items"][1],
                         {"id":42,"gildraProbeStat":2,"gildraProbeAmount":14})
        self.assertEqual(trial["bonusStats"],player["bonusStats"])
        with self.assertRaises(ValueError):
            perturb(request,2,14,2)
        for stat,amount,slot in ((-1,4,None),(39,4,None),(0,float("nan"),None),(0,4,-1)):
            with self.assertRaises(ValueError):
                perturb(request,stat,amount,slot)
        self.assertEqual(original,request)

    def test_trials_share_only_read_only_data(self):
        from market_search import weapon_perturb
        def player_of(value):
            return value["raid"]["parties"][0]["players"][0]
        player = {"rotation":{"priorityList":[{}]}, "bonusStats":{"stats":[3],"pseudoStats":[7]},
                  "equipment":{"items":[{"id":42},{"id":42},{}]}}
        request = {"raid":{"parties":[{"players":[player,{}]},{}]}, "simOptions":{"iterations":5}}
        original = copy.deepcopy(request)
        a = perturb(request,0,4)
        b = weapon_perturb(a,0,5)
        c = perturb(b,2,7,1)
        self.assertIs(player_of(c)["rotation"],player["rotation"])
        self.assertEqual(player_of(a)["bonusStats"]["pseudoStats"],[7])
        self.assertEqual(player_of(b)["bonusStats"]["pseudoStats"][0],12)
        self.assertEqual(player_of(b)["equipment"],player["equipment"])
        self.assertEqual(player_of(c)["bonusStats"]["stats"][0],7)
        self.assertEqual(original,request)
