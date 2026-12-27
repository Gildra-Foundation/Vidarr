import unittest

from .fury90_import import archive
from .fury90_jade import evidence


class JadeAllocation(unittest.TestCase):
    def setUp(self):
        _, self.items, _ = archive()

    def test_only_the_five_tier_pieces_change(self):
        table = evidence(self.items)
        self.assertEqual(len(table), 5)
        self.assertEqual(
            table["head"], dict(simc=[133, 58, 0, 0], armory=[124, 0, 67, 0])
        )
        self.assertEqual(
            [
                sum(r["armory"][i] - r["simc"][i] for r in table.values())
                for i in range(4)
            ],
            [-152, 269, 13, -128],
        )

    def test_reject_unverified_modifiers_and_ratings(self):
        piece = self.items["legs"]
        piece["modifiers"] = [{"type": 64, "value": 1}]
        with self.assertRaisesRegex(ValueError, "Jade"):
            evidence(self.items)
        del piece["modifiers"]
        stat = next(v for v in piece["stats"] if v["type"]["type"] == "HASTE_RATING")
        stat["value"] += 1
        with self.assertRaisesRegex(ValueError, "discrepancy"):
            evidence(self.items)
        stat["value"] -= 1
        piece["level"]["value"] -= 1
        with self.assertRaisesRegex(ValueError, "stamina"):
            evidence(self.items)

    def test_exact_armory_overrides_and_disjoint_control(self):
        from .fury90_jade_native import controls

        commands = controls(self.items)
        self.assertEqual(commands["base"], {})
        self.assertEqual(
            commands["fixed"]["head"],
            "head=,id=271456,bonus_id=6652/12846/13440/13692/13696/13698,stats=167strint_3369sta_124crit_67mastery",
        )
        self.assertEqual(commands["bare"]["head"], "head=,id=271456,ilevel=321")
        for slot, command in commands["fixed"].items():
            self.assertNotIn("redirected_base_stats", command)
            self.assertIn("redirected_base_stats", commands["equivalent"][slot])
            self.assertNotIn(",stats=", commands["equivalent"][slot])
        self.assertNotIn("off_hand", commands["fixed"])

    def test_unrelated_changes_rejected(self):
        from .fury90_jade_native import controls, verify_changes

        commands = controls(self.items)["fixed"]
        ratings = evidence(self.items)
        before = {"off_hand": dict(id=268214)}
        after = {"off_hand": dict(id=268214)}
        for slot in commands:
            vector = [0] * 46
            vector[27:31] = ratings[slot]["simc"]
            before[slot] = dict(name=slot, gildra_applied_stats_v1=vector)
            vector = vector.copy()
            vector[27:31] = ratings[slot]["armory"]
            after[slot] = dict(
                name=slot,
                gildra_applied_stats_v1=vector,
                encoded_item=slot + commands[slot].split("=", 1)[1],
                **{
                    k: v
                    for k, v in zip(
                        (
                            "crit_rating",
                            "haste_rating",
                            "mastery_rating",
                            "versatility_rating",
                        ),
                        vector[27:31],
                    )
                    if v
                }
            )
        verify_changes(before, after, ratings, commands)
        after["off_hand"]["id"] = 1
        with self.assertRaisesRegex(ValueError, "off_hand"):
            verify_changes(before, after, ratings, commands)
        after["off_hand"]["id"] = 268214
        after["chest"]["gildra_applied_stats_v1"][0] += 1
        with self.assertRaisesRegex(ValueError, "chest"):
            verify_changes(before, after, ratings, commands)
