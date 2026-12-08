from collections import Counter
import math
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

from player_gear import Worn
from set_effects import compare_winners, summarize


def control(ident, scores):
    return dict(bonuses=[dict(id=ident,name=f"Set {ident}",count=2)],scores=scores)


class Thresholds(unittest.TestCase):
    def test_loss_and_gain_are_a_joint_paired_difference(self):
        lost,gained = control(122,[90,94]),control(162,[110,116])
        result = summarize(dict(lost=lost,gained=gained),[100,102],[120,130],
                           Counter({122:2}),Counter({162:2}))
        self.assertEqual(result["controlFights"],4)
        self.assertEqual(result["withoutGain"],21)
        self.assertEqual(result["gain"],3)
        self.assertAlmostEqual(result["standardError"],3)
        self.assertNotIn("scores",str(result))

    def test_lost_bonus_has_the_opposite_sign_and_can_outweigh_an_item(self):
        off=control(122,[87,90])
        result=summarize(dict(lost=off,gained=dict(bonuses=[])),[100,103],[105,108],
                         Counter({122:2}),Counter({122:1}))
        self.assertEqual((result["gain"],result["withoutGain"],result["controlFights"]),(-13,18,2))

    def test_reject_incomplete_or_unrelated_control(self):
        for row in [control(122,[1]),control(122,[1,math.inf]),control(122,[1,-1]),
                    control(122,[1,True]),control(777,[1,2]),control(122,[1,2])|dict(bonuses=[]),
                    control(122,[1,2])|dict(bonuses=control(122,[])["bonuses"]*2)]:
            with self.assertRaises(ValueError):
                summarize(dict(lost=row,gained=dict(bonuses=[])),[3,3],[4,4],
                          Counter({122:2}),Counter({122:1}))

    def setUp(self):
        self.player=SimpleNamespace(original=(Worn(1),Worn(2)),request={},
            catalog=SimpleNamespace(items={1:dict(setId=122),2:dict(setId=122),3:{},4:{}}))
        self.winner=dict(changes=[1],dps=112)
        self.battles=Mock()
        self.battles.measure.return_value=[[110,114]]
        self.args=(None,self.player,dict(bestDps=self.winner,bestValue=self.winner),[100,102],
                   lambda row:(Worn(1),Worn(3)),self.battles,lambda:None)

    @patch("set_effects.simulate")
    def test_one_control_for_duplicate_goals_and_none_for_same_membership(self,probe):
        probe.return_value=dict(lost=control(122,[90,92]),gained=dict(bonuses=[]))
        result=compare_winners(*self.args)
        self.assertEqual(result["bestDps"],result["bestValue"])
        self.assertEqual(result["bestDps"]["gain"],-10)
        self.assertEqual(probe.call_count,1)
        self.player.original=(Worn(1),Worn(4))
        self.assertEqual(compare_winners(*self.args),{})
        self.assertEqual(probe.call_count,1)

    @patch("set_effects.simulate")
    def test_failures_do_not_change_winners_or_hide_cancellation(self,probe):
        probe.side_effect=RuntimeError()
        self.assertEqual(compare_winners(*self.args)["bestDps"],{"unavailable":True})
        self.assertEqual(self.winner,dict(changes=[1],dps=112))
        probe.side_effect=InterruptedError()
        with self.assertRaises(InterruptedError):
            compare_winners(*self.args)

    @patch("set_effects.simulate")
    def test_unmodeled_threshold_and_wrong_scores(self,probe):
        probe.return_value=dict(lost=dict(bonuses=[]),gained=dict(bonuses=[]))
        self.assertEqual(compare_winners(*self.args),{})
        self.battles.measure.assert_not_called()
        probe.return_value=dict(lost=control(122,[90,92]),gained=dict(bonuses=[]))
        self.battles.measure.return_value=[[110,118]]
        self.assertEqual(compare_winners(*self.args)["bestValue"],{"unavailable":True})
