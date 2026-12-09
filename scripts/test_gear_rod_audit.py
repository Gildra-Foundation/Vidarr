"""Mutation tests for the complete dungeon pool check."""
import unittest
from unittest.mock import patch

import gear_rod_audit as audit
from pathlib import Path


class RankingTest(unittest.TestCase):
    def setUp(self):
        self.pool = dict(spec="rogue-combat",baseline=50,rows=[
            dict(id=18321,dps=60,dpsPerUnit=10,standardError=0.1),
            dict(id=18376,dps=80,dpsPerUnit=30,standardError=0.5)],
            rejected=[871],winner=18376)
        swap = dict(item=dict(id=18376),oldItem={},acquisition="loot",sources=[dict(location="dire-maul")])
        self.job = dict(revision=audit.OLD,engineRevision=audit.ENGINE,effectRevision=audit.UPSTREAM,
                        mode="full",slots=[14],locations=["dire-maul"],foreignGuestHTTP=404,domainExhausted=True,
                        visited=4,domainSize="4",scored=3,simulationFights=2250,baselineDps=50,
                        bestDps=dict(changes=[swap],dps=80,gain=30,gainStandardError=0.5,copper=0))

    def verify(self,**changes):
        live = self.job|dict(revision=audit.NEW)|changes
        with patch.object(audit,"read",side_effect=[self.pool,self.job,live]):
            audit.verify_pool(Path("."),"rogue-combat-18321",True)

    def test_exact_replay(self):
        self.verify()
        with self.assertRaises(ValueError):
            self.verify(revision=audit.OLD)

    def test_missing_rejected_option_or_fight(self):
        for key in ("visited","simulationFights","scored","foreignGuestHTTP"):
            self.job[key] -= 1
            with self.assertRaises(ValueError):
                self.verify()
            self.job[key] += 1

    def test_changed_source_and_false_winner(self):
        swap, = self.job["bestDps"]["changes"]
        swap["item"]["id"] = 18321
        with self.assertRaises(ValueError):
            self.verify()
        swap["item"]["id"] = 18376
        swap["sources"][0]["location"] = "wailing-caverns"
        with self.assertRaises(ValueError):
            self.verify()


if __name__=="__main__":
    unittest.main()
