"""Numerical controls for the disputed-level audit, with no simulator dependencies."""

import json
import unittest

from .fury_levels_m92 import (
    DIGEST,
    OFFICIAL_SHA,
    curve,
    fixed_preview,
    previews,
    reconstruct,
)
from .fury_levels_m92_sources import BUILDS, OFFICIAL, SOURCE, checked


def lot(bonuses, drop=0, tuning=0, item=1):
    return dict(
        item=item,
        drop=drop,
        tuning=tuning,
        required=90,
        change=dict(contextId=0, modifiers=[], bonusIds=bonuses),
    )


class DisputedLevels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = json.loads(checked(SOURCE, DIGEST))
        cls.db = cls.sources[BUILDS[0]]

    def test_explicit_drop_does_not_imply_which_cap_policy_is_correct(self):
        bonus = {13900: {"contentTuningDefaultOnly": True}}
        for db in self.sources.values():
            check = reconstruct(lot([13900], 90, 3085), db, bonus)
            self.assertEqual(
                (check.rule, check.cap, check.modeled, check.alternative),
                ("cap", 83, 133, 253),
            )
            with self.assertRaisesRegex(ValueError, "missing explicit drop"):
                reconstruct(lot([13900], 0, 3085), db, bonus)

    def test_fixed_bonus_preview_ignores_only_non_level_changes(self):
        official = json.loads(checked(OFFICIAL, OFFICIAL_SHA))
        row = lot([6652, 13559], item=188029)
        check = reconstruct(row, self.db, {13559: dict(defaultLevel=60, offset=10)})
        self.assertEqual((check.modeled, check.alternative), (29, 70))
        self.assertEqual(fixed_preview(row, self.db, official), 70)
        self.assertIsNone(fixed_preview(dict(row, drop=60), self.db, official))
        self.assertIsNone(fixed_preview(lot([9054], item=188029), self.db, official))
        with self.assertRaisesRegex(ValueError, "inconsistent fixed level"):
            reconstruct(row, self.db, {13559: dict(defaultLevel=60, offset=9)})

    def test_tied_legacy_curves_and_redirects(self):
        self.assertEqual(curve([[0, 1], [2, 2]], 1), 2)
        check = reconstruct(lot([3628], 40), self.db, {})
        self.assertEqual((check.modeled, check.alternative), (16, 17))
        ops = {b: {"contentTuningDefaultOnly": True} for b in (4790, 6682)}
        collision = reconstruct(lot([4790, 4791], 30, 10), self.db, ops)
        self.assertEqual(
            (collision.rule, collision.modeled, collision.alternative),
            ("priority", 33, 30),
        )

    def test_only_exact_bare_previews_qualify(self):
        refs = previews()
        self.assertEqual(refs["eu", 245855], (220, 90))
        self.assertNotIn(("eu", 245846), refs)
        self.assertEqual(
            [
                reconstruct(lot([], item=245846), self.sources[build], {}).modeled
                for build in BUILDS
            ],
            [24, 90],
        )
        modified = lot([], item=245855)
        modified["change"]["modifiers"] = [dict(type=28, value=3615)]
        with self.assertRaisesRegex(ValueError, "not a bare template"):
            reconstruct(modified, self.db, {})
