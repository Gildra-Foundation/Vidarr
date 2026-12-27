import json
from copy import deepcopy
from unittest import TestCase

from compile import ROOT, emit_fury_provisions


class FuryProvisions(TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "fury_provisions.json").read_text())
        self.manifest = json.loads((ROOT / "manifest.json").read_text())
        self.lines = []

    def test_native_m52_constants(self):
        emit_fury_provisions(self.data, self.manifest, self.lines.append)
        self.assertEqual(
            self.lines,
            [
                "pub const FURY_FOOD_STRENGTH:f64=50.0;",
                "pub const FURY_AUGMENTATION_STRENGTH:f64=25.0;",
                "pub const FURY_FLASK_MASTERY_RATING:f64=165.0;",
                "pub const FURY_POTION_STRENGTH:f64=695.0;",
                "pub const FURY_POTION_DURATION_MS:u64=30000;",
                "pub const FURY_POTION_COOLDOWN_MS:u64=300000;",
            ],
        )

    def reject(self, data, manifest):
        with self.assertRaises(ValueError):
            emit_fury_provisions(data, manifest, self.lines.append)
        self.assertEqual(self.lines, [])

    def test_incompatible_snapshot_or_profile(self):
        for key, value in (
            ("version", 2),
            ("version", True),
            ("build", "other"),
            ("level", 89),
            ("spec", 71),
            ("race", "orc"),
            ("sources", ["other:sc_warrior.cpp"]),
            ("potion_duration_ms", 30001),
            ("potion_cooldown_ms", 100000),
            ("potion_condition", "buff.recklessness.up"),
        ):
            with self.subTest(key=key):
                self.reject(self.data | {key: value}, self.manifest)
        for key in ("build", "level", "revision"):
            with self.subTest(manifest=key):
                self.reject(self.data, self.manifest | {key: "other"})

    def test_changed_dbc_inputs_even_if_rounded_stat_unchanged(self):
        for key, field in (
            ("food", "coefficient"),
            ("augmentation", "index"),
            ("flask", "spell"),
            ("potion", "coefficient"),
        ):
            with self.subTest(key=key):
                data = deepcopy(self.data)
                data["inputs"][key][field] += 0.000001 if field == "coefficient" else 1
                self.reject(data, self.manifest)
        self.data["inputs"]["trinket_cr"] = 1.0
        self.reject(self.data, self.manifest)

    def test_changed_rounded_stats(self):
        for key in (
            "food_strength",
            "augmentation_strength",
            "flask_mastery_rating",
            "potion_strength",
        ):
            with self.subTest(key=key):
                self.reject(self.data | {key: self.data[key] + 1}, self.manifest)
