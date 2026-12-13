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
