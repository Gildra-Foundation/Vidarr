from collections import Counter
import math
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

from player_gear import Worn
from set_effects import compare_winners, missing_threshold, summarize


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

    @patch("set_effects.simulate")
    def test_partial_ironweave_and_postmaster_crossings_are_unavailable(self,probe):
        for ident,left,right in ((520,3,4),(520,4,3),(520,1,4),(520,6,2),(520,5,6),(81,1,3)):
            with self.subTest(ident=ident,left=left,right=right):
                self.player.catalog.items={i:dict(setId=ident) for i in range(1,7)}
                self.player.original=tuple(Worn(i) for i in range(1,left+1))
                gear=tuple(Worn(i) for i in range(1,right+1))
                result=compare_winners(*self.args[:4],lambda _:gear,*self.args[5:])
                self.assertEqual(result,dict(bestDps=dict(unavailable=True),bestValue=dict(unavailable=True)))
        probe.assert_not_called()
        self.battles.measure.assert_not_called()

    def test_only_crossed_unsupported_bonuses_block_a_comparison(self):
        for left,right in ((0,1),(1,2),(2,3),(4,5),(6,7),(4,4)):
            self.assertFalse(missing_threshold(Counter({520:left}),Counter({520:right})))
        self.assertTrue(missing_threshold(Counter({520:1,81:3}),Counter({520:2})))
