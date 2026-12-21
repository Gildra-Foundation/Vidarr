import unittest
from unittest.mock import patch
from pathlib import Path
from player_gear import Worn
from neck_equivalence import allowed, canonical_neck, SCORER, TABLE


class PassiveNecks(unittest.TestCase):
    def test_gate(self):
        actor = dict(dpsWarrior={}, equipment={}, rotation={"itemId": 10646})
        with patch("neck_equivalence.checksum", return_value=SCORER):
            self.assertTrue(allowed(Path("score"), actor))
            for change in (dict(itemSwap={}), dict(enableItemSwap=True), dict(database={}),
                           dict(rotation={"a": [{"itemId": "12034"}]}), dict(dpsWarrior=None)):
                self.assertFalse(allowed(Path("score"), dict(actor, **change)))
        with patch("neck_equivalence.checksum", return_value="other"):
            self.assertFalse(allowed(Path("score"), actor))

    def test_certificates(self):
        self.assertEqual(len(TABLE), 352)
        for (src, suffix), target in TABLE.items():
            self.assertNotIn((target, suffix), TABLE)
            a = (Worn(), Worn(src, suffix)) + (Worn(),)*15
            b = (Worn(), Worn(target, suffix)) + (Worn(),)*15
            self.assertEqual(canonical_neck(a), b)
            self.assertEqual(canonical_neck(b), b)
            for x in (Worn(src, suffix, 1), Worn(src, 0), Worn(src, 99999), Worn(99999, suffix)):
                gear = (Worn(), x) + (Worn(),)*15
                self.assertIs(canonical_neck(gear), gear)
            moved = (a[1], Worn()) + a[2:]
            self.assertIs(canonical_neck(moved), moved)

    def test_receipts_and_progression(self):
        from types import SimpleNamespace
        from combat_batches import Battles, CombatPool
        from collections import Counter
        class Scorer(CombatPool):
            def score_many(self, requests):
                calls.extend(requests)
                result = []
                for r in requests:
                    opt = r["simOptions"]
                    n = int(opt["randomSeed"])
                    result.append(list(range(n, n+opt["iterations"])))
                return result
        calls = []
        actor = dict(dpsWarrior={}, equipment={"items": []})
        req = dict(raid=dict(parties=[dict(players=[actor])]), encounter={},
                   simOptions=dict(iterations=750, useLabeledRands=True, randomSeed="42"))
        player = SimpleNamespace(request=req, catalog=None)
        a = (Worn(), Worn(12034, 12725))+(Worn(),)*15
        b = (Worn(), Worn(12025, 12725))+(Worn(),)*15
        counts = Counter()
        with patch("neck_equivalence.checksum", return_value=SCORER):
            engine = Battles(Scorer(Path("test")), player, None, counts)
        for n in (32, 100, 750):
            self.assertEqual(engine.measure([a,b],n), [list(range(42,42+n))]*2)
        self.assertEqual(counts["simulationFights"], 750)
        self.assertEqual(counts["cacheHits"], 3)
        self.assertEqual([x["simOptions"]["iterations"] for x in calls], [32,68,325,325])
        self.assertEqual(calls[0]["raid"]["parties"][0]["players"][0]["equipment"]["items"][1]["id"], 12034)
        self.assertEqual(engine.measure([b], 750), [list(range(42,792))])
        engine.measure([b], 750, {"duration": 30})
        self.assertEqual(counts["simulationFights"], 1500)
