import unittest

from verify_murloc_eye import meter


def probe(*targets):
    return {"actions":[{"id":{"RawId":{"SpellId":1292675}}, "targets":targets}]}


class EyeCounters(unittest.TestCase):
    def test_inactive_player_row_does_not_count_as_enemy(self):
        r=meter(probe(dict(hits=5,misses=2,crits=1,damage=12),dict(unit_index=1)))
        self.assertEqual(r,dict(casts=8,damage=12,crits=1,misses=2))

    def test_damage_to_self_is_rejected(self):
        with self.assertRaisesRegex(ValueError,"Wrong target"):
            meter(probe(dict(hits=2,damage=4),dict(unit_index=1,hits=1,damage=2)))

    def test_effect_missing_or_periodic(self):
        for event in ({"actions":[]},probe(dict(hits=1,ticks=1,damage=4)),probe(dict(misses=1,damage=0))):
            with self.assertRaises(ValueError):
                meter(event)
