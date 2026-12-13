import unittest

from verify_incoming_events import validate


class IncomingEvents(unittest.TestCase):
    def test_self_damage_does_not_count_as_enemy_attack(self):
        row = dict(id=18326,spec="paladin-retribution",tank=False,shield=False,taken=10,
                   enemyDamage=0,blocks=0,damage={},procs=0,mana=0)
        validate(row)
        validate(row | dict(tank=True,enemyDamage=500,damage={"1302193":5}))
        for invalid in [dict(enemyDamage=5),dict(tank=True),dict(damage={"1302193":5}),
                        dict(damage=0),dict(procs=False),dict(enemyDamage=float("nan"))]:
            with self.assertRaises(ValueError):
                validate(row | invalid)

    def test_block_and_mana_have_distinct_triggers(self):
        row = dict(id=276742,spec="warrior-fury",tank=True,shield=False,
                   enemyDamage=600,blocks=0,damage={},procs=0,mana=0)
        validate(row)
        validate(row | dict(shield=True,blocks=1,damage={"1308777":20}))
        validate(row | dict(id=274651,spec="paladin-retribution",procs=1,mana=88))
        for invalid in [dict(blocks=1),dict(shield=True),dict(damage={"1308777":20}),
                        dict(id=274651,procs=1,mana=88),dict(id=274651,spec="paladin-retribution")]:
            with self.assertRaises(ValueError):
                validate(row | invalid)
