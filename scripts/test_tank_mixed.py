import json
import unittest

from verify_tank_alternatives import mixed_sources


def action(kind, casts=1, amount=40):
    return {"name":kind+"_Private", "num_executes":{"mean":casts}, "actual_amount":{"mean":amount}}


class MixedIncoming(unittest.TestCase):
    def test_require_both_without_player_names(self):
        doc = mixed_sources([{"name":"GearTest","stats":[action("spell_nuke"),action("melee_main_hand")]}])
        self.assertEqual(set(doc),{"spell_nuke","melee_main_hand"})
        self.assertNotIn("Private",json.dumps(doc))

    def test_reject_incomplete_or_inactive(self):
        melee = action("melee_main_hand")
        spell = action("spell_nuke")
        for actions in ([melee], [spell], [spell,melee,melee], [melee,action("spell_nuke",0)],
                        [spell,action("melee_main_hand",amount=0)], [spell,action("melee_main_hand",float("nan"))]):
            with self.subTest(actions=actions), self.assertRaises(ValueError):
                mixed_sources([{"name":"GearTest","stats":actions}])


if __name__=="__main__":
    unittest.main()
