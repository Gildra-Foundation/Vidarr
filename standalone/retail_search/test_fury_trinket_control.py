from copy import deepcopy
from unittest import TestCase
from .fury_trinket_control import (
    LOST,
    SPEC,
    check_trial,
    replace_response,
    validate_scope,
)


class TrinketControlTests(TestCase):
    def test_only_exact_pair_can_replace_weapon_set_correction(self):
        pair = dict(
            name=f"eu.{SPEC}", purchases=[["TRINKET_2"], ["TRINKET_1"]], lost=[LOST]
        )
        unrelated = dict(pair, purchases=[["FEET"]], lost=[])
        self.assertEqual(validate_scope(enumerate([unrelated, pair])), 1)
        for invalid in (
            dict(pair, purchases=[["TRINKET_2"]]),
            dict(pair, purchases=[["MAIN_HAND"]]),
            dict(pair, lost=[]),
            dict(pair, lost=[LOST, 123]),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_scope(enumerate([invalid]))

    def test_joint_control_replaces_previous_loss_once(self):
        rows = [
            dict(spec=SPEC, lost=str(LOST), ratio=0.93),
            dict(spec="other", lost=str(LOST), ratio=0.9),
        ]
        replace_response(rows, 200, 150)
        self.assertEqual([r["ratio"] for r in rows], [0.75, 0.9])
        for bad in ([], [rows[0], rows[0]]):
            with self.assertRaises(ValueError):
                replace_response(bad, 200, 150)
        with self.assertRaises(ValueError):
            replace_response(rows, 200, float("nan"))

    def test_stat_only_control_requires_equal_gear_and_buffs(self):
        def item(ident, stats):
            return dict(
                id=ident,
                gildra_applied_stats_v1=stats,
                gildra_no_item_effects=ident == 0,
            )

        base = dict(
            gear=dict(
                trinket1=item(270175, [0, 149]),
                trinket2=item(270173, [197, 0]),
                head=item(123, []),
            ),
            collected_data=dict(buffed_stats=dict(strength=500), dps=dict(mean=100)),
        )
        trial = deepcopy(base)
        trial["gear"]["trinket2"] = item(0, [197, 0])
        self.assertEqual(check_trial(base, trial, ["trinket2"]), 100)
        for slot, data in (
            ("trinket2", item(0, [198, 0])),
            ("trinket2", item(9, [197, 0])),
            ("head", item(124, [])),
        ):
            bad = deepcopy(trial)
            bad["gear"][slot] = data
            with self.assertRaises(ValueError):
                check_trial(base, bad, ["trinket2"])
        trial["collected_data"]["buffed_stats"]["strength"] += 1
        with self.assertRaises(ValueError):
            check_trial(base, trial, ["trinket2"])
