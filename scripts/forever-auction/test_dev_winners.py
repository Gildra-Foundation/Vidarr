"""Regression cases for independent DEV dungeon ranking."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from player_gear import Worn
from variants import Variant
from verify_dev_winners import neck_ranking


class DungeonRanking(unittest.TestCase):
    def setUp(self):
        self.items = [{}, {"id": 2}]
        self.control = {"raid":{"parties":[{"players":[{"equipment":{"items":self.items}}]}]}}
        self.player = SimpleNamespace(faction=1, catalog=SimpleNamespace(items={1:{}, 2:{}}),
                                      original=[Worn(0), Worn(2)], eligible_slots=lambda item: [1],
                                      valid=lambda gear: True)
        self.sources = [{"location":"scholomance","npcId":10506}]
        self.change = dict(sources=self.sources, acquisition="loot")
        self.row = dict(bestDps=dict(changes=[self.change]), locations=["scholomance"],
                        domainExhausted=True, scored=3, simulationFights=2250)

    def ranking(self, alternative):
        def drops(book, locations, faction):
            self.assertEqual((locations,faction),(["scholomance"],1))
            book.drops = {Variant(i):self.sources for i in (1,2)}

        def score(control):
            self.assertIs(control,self.control)
            self.assertEqual(self.items[1],{"id":1})
            return alternative

        with patch("verify_dev_winners.add_drops", drops):
            return neck_ranking(SimpleNamespace(score=score), self.control, self.player,
                                self.row, [100]*750, [105]*750)

    def test_confidence_and_exhaustion(self):
        # Higher mean but too uncertain to displace the confirmed result.
        scores = self.ranking([0,212]*375)
        self.assertEqual([r["gain"] for r in scores],[6,5])
        self.assertEqual(self.items[1],{"id":2})
        for patch_ in (dict(scored=2),dict(simulationFights=1500),dict(domainExhausted=False)):
            with self.subTest(patch=patch_), self.assertRaises(ValueError), patch.dict(self.row,patch_):
                self.ranking([101]*750)

    def test_reject_better_alternative_wrong_source_and_incomplete_samples(self):
        for alternative in ([106]*750, [101]*749, [101]*751, [float("inf")]*750):
            with self.assertRaises(ValueError):
                self.ranking(alternative)
            self.assertEqual(self.items[1],{"id":2})
        self.change["sources"] = [{"location":"different"}]
        with self.assertRaisesRegex(ValueError,"provenance"):
            self.ranking([101]*750)
