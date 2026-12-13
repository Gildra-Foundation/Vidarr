import unittest

from verify_defensive_events import validate


class DefensiveEvents(unittest.TestCase):
    def setUp(self):
        self.base = dict(enemyDamage=0, damage={}, mana=0, procs=0, taken=10.5, scores="a")
        self.hit = self.base | dict(enemyDamage=400)

    def test_self_damage_is_not_ignored(self):
        full = self.base | dict(taken=10.4)
        validate("paladin-retribution",18351,"none",full,self.base)
        for changed in (self.base, full | dict(scores="b"), full | dict(enemyDamage=10)):
            with self.assertRaises(ValueError):
                validate("paladin-retribution",18351,"none",changed,self.base)
        with self.assertRaises(ValueError):
            validate("warrior-fury",18351,"none",full,self.base)

    def test_retaliation_is_physical_only(self):
        ring = self.hit | dict(damage={"15438":3})
        validate("warrior-fury",11669,"physical",ring,self.hit)
        validate("warrior-fury",11669,"fire",self.hit,self.hit)
        for mode, full in (("physical",self.hit),("fire",ring),("none",self.hit)):
            with self.assertRaises(ValueError):
                validate("warrior-fury",11669,mode,full,self.hit)

    def test_mitigation_requires_measurement(self):
        for ident,mode in ((13955,"physical"),(18351,"fire"),(11810,"physical"),(11810,"fire")):
            validate("warrior-fury",ident,mode,self.hit | dict(enemyDamage=390),self.hit)
            for value in (0,400,410):
                with self.assertRaises(ValueError):
                    validate("warrior-fury",ident,mode,self.hit | dict(enemyDamage=value),self.hit)
