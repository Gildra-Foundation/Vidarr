from copy import deepcopy
from unittest import TestCase

from .fury90_keeper import FIGHTS, MODES, rating, summarize, trace

AMOUNT = 120.28349553465361
TRACE = """0.100 RPPM: proc_focus_of_ulatek_1292065_rppm base=6.000 coeff=1.000 scales=0 blp=enabled
0.100 attempts to proc focus_of_ulatek on action auto_attack_mh: 1
0.130 gains Buff 'focus_of_ulatek'
0.130 ArchiveSlayer gains 120.00 haste_rating (temporary)
1.100 attempts to proc focus_of_ulatek on action_proc Perfected Guillotine: 1
1.130 gains Buff 'focus_of_ulatek'
1.130 ArchiveSlayer gains 168.00 haste_rating (temporary)
1.200 attempts to proc focus_of_ulatek on action_proc Venomfang: 0
12.130 ArchiveSlayer loses 168.00 haste_rating (temporary)
12.130 decrements Buff 'focus_of_ulatek'
13.130 ArchiveSlayer loses 120.00 haste_rating (temporary)
13.130 loses Buff 'focus_of_ulatek'
"""


class Keeper(TestCase):
    def test_driver_disabled_without_fallback_101_percent_chance(self):
        self.assertEqual(MODES["base"], [])
        self.assertEqual(
            MODES["off"],
            [
                "override.spell_data=spell.1292065.proc_chance=0",
                "override.spell_data=spell.1292065.rppm=0",
            ],
        )
        self.assertEqual(
            MODES["plain"], ["override.spell_data=effect.1317727.base_value=0"]
        )

    def test_native_rounding_and_async_expiry(self):
        self.assertEqual(
            [rating(AMOUNT, n, True) for n in range(11)],
            [0, 120, 288, 433, 577, 721, 866, 1010, 1154, 1299, 1443],
        )
        self.assertEqual(trace(TRACE, AMOUNT, True), 2)
        self.assertEqual(trace(TRACE.replace("168.00", "120.00"), AMOUNT, False), 2)

    def test_reject_stale_traces(self):
        for change in (
            ("base=6.000", "base=7.000"),
            ("12.130", "12.131"),
            ("168.00", "169.00"),
            ("0.130", "0.100"),
            ("Venomfang", "unrelated"),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                trace(TRACE.replace(*change), AMOUNT, True)

    def test_keep_static_stats_and_item_identity_with_driver_off(self):
        player = dict(
            gear=dict(trinket1=dict(id=270165, ilevel=321)),
            race="maghar_orc",
            level=90,
            specialization="Fury Warrior",
            talents="fixed",
            buffs=[],
            collected_data=dict(
                dps=dict(count=FIGHTS, mean=100, mean_std_dev=1),
                buffed_stats=dict(strength=159),
            ),
        )
        report = dict(
            git_revision="18428cd",
            no_networking=True,
            sim=dict(players=[player], options={}, overrides={}),
        )
        full = deepcopy(report)
        self.assertEqual(summarize("off", report, full, {}, AMOUNT)["starts"], 0)
        for field, value in (
            ("gear", {}),
            ("buffs", [dict(spell=1295582)]),
            ("talents", "other"),
            ("collected_data", dict(player["collected_data"], buffed_stats={})),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                sample = deepcopy(report)
                sample["sim"]["players"][0][field] = value
                summarize("off", sample, full, {}, AMOUNT)
