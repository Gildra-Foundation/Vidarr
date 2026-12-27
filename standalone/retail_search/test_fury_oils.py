from unittest import TestCase

from .fury_oils import compare, LOTS


def snapshot(pair, slot, oiled):
    item, level = LOTS[pair]
    stats = [0] * 46
    amount = 16 if oiled else 0
    stats[27:29] = [amount, amount]
    gear = {
        hand: dict(
            id=item if hand == slot else 1,
            ilevel=level if hand == slot else 331,
            unknown_bonus_count=0,
            gildra_applied_stats_v1=stats.copy(),
        )
        for hand in ("main_hand", "off_hand")
    }
    warnings = []
    if oiled and level < 120:
        warnings.append(
            f"(id=8052) requires a minimum ilevel of 120, item 'gildra_candidate' has {level}"
        )
    ratings = dict(crit_rating=900 + 2 * amount, haste_rating=800 + 2 * amount)
    return (
        dict(gear=gear, collected_data=dict(buffed_stats=dict(stats=ratings))),
        warnings,
    )


class OilAudit(TestCase):
    def test_minimum_warning_does_not_remove_simc_stats(self):
        for pair, (_, level) in LOTS.items():
            for slot in ("main_hand", "off_hand"):
                bare = snapshot(pair, slot, False)
                oiled = snapshot(pair, slot, True)
                result = compare(pair, slot, [0] * 46, bare, oiled)
                self.assertEqual(
                    result["simc_8052_min_level_warning"], int(level < 120)
                )
                self.assertEqual(result["weapon_oiled_crit"], 16)
                self.assertEqual(result["actor_oiled_haste"], 832)

    def test_reject_incomplete_or_inconsistent_snapshots(self):
        pair, slot = (1925, 1288870015), "main_hand"
        bare = snapshot(pair, slot, False)
        for error in ("bare", "warning", "other_stat", "other_hand", "actor"):
            with self.subTest(error=error):
                stats = [0] * 46
                oiled = snapshot(pair, slot, True)
                player, warnings = oiled
                if error == "bare":
                    stats[45] = 1
                elif error == "warning":
                    warnings.clear()
                elif error == "other_stat":
                    player["gear"][slot]["gildra_applied_stats_v1"][45] = 1
                elif error == "other_hand":
                    player["gear"]["off_hand"]["gildra_applied_stats_v1"][27] = 0
                else:
                    player["collected_data"]["buffed_stats"]["stats"][
                        "crit_rating"
                    ] -= 16
                with self.assertRaises(ValueError):
                    compare(pair, slot, stats, bare, oiled)
