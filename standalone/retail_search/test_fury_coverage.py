from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from . import fury_coverage as guard


class FuryCoverage(TestCase):
    def test_require_explicit_native_proof(self):
        clean = dict(nativeNoItemEffects=True)
        self.assertIsNone(guard.reason(clean, clean))
        for value in (
            None,
            {},
            dict(nativeNoItemEffects=1),
            dict(nativeNoItemEffects=False),
        ):
            self.assertEqual(guard.reason(clean, value), guard.UNKNOWN)
            self.assertEqual(guard.reason(value, clean), guard.UNKNOWN)
        self.assertEqual(
            guard.reason(clean, dict(clean, nativeItemEffectsV1={})), guard.UNKNOWN
        )
        spells = dict(spells=[dict(spellId=226221)], handlers=[])
        probe = dict(nativeItemEffectsV1=spells)
        self.assertEqual(guard.reason(clean, probe), "native_spell")
        spells["handlers"].append(dict(spellId=1259213))
        self.assertEqual(guard.reason(clean, probe), "native_handler")

    def test_same_id_distinct_variants_and_missing_realm(self):
        def variant(bonus, reason):
            return guard.Variant(
                237922, f"gildra_candidate,id=237922,bonus_id={bonus}", 0, reason
            )

        index = {
            (127, "a"): variant(12246, None),
            (127, "b"): variant(8960, "native_handler"),
        }
        a = "legs=" + index[127, "a"].encoded
        b = "legs=" + index[127, "b"].encoded
        offers = [
            (a, [127, "a", [], "LEGS", 237922]),
            (b, [127, "b", [], "LEGS", 237922]),
        ]
        with patch.object(guard, "catalog", return_value=index):
            self.assertEqual(
                guard.coverage(Path(), iter(offers)), {a: (), b: ("native_handler",)}
            )
            unknown = (a, [1403, "a", [], "LEGS", 237922])
            for pair in ((unknown, offers[0]), (offers[0], unknown)):
                self.assertEqual(guard.coverage(Path(), pair), {a: (guard.UNKNOWN,)})
            with self.assertRaises(ValueError):
                guard.coverage(Path(), [(b, offers[0][1])])
            with self.assertRaises(ValueError):
                guard.coverage(Path(), [(a, [127, "a", [], "LEGS", 237923])])

    def test_reject_ambiguous_or_different_probe(self):
        req = dict(change=dict(itemId=245750), lots=[[1403, 1]])
        base = {
            "a": (req, dict(enhancements=dict(socketCount=0), nativeNoItemEffects=True))
        }
        other = {"a": (dict(req, change=dict(itemId=245751)), None)}
        for plans in ([base, other], [base, {}, base, {}], [{}, other]):
            with patch.object(guard, "pages", side_effect=plans), self.assertRaises(
                ValueError
            ):
                guard.catalog(Path())

    def test_fallback_is_union_per_command(self):
        rows = [
            ("a", 1, 2, None),
            ("a", 1, 2, "native_spell"),
            ("a", 1, 2, "native_handler"),
            ("b", 2, 0, None),
        ]
        self.assertEqual(
            guard.merge(rows), {"a": ("native_handler", "native_spell"), "b": ()}
        )
        groups = {r["group"]: r for r in guard.report(rows)}
        self.assertEqual(groups["fallback"]["commands"], 1)
        self.assertEqual(groups["fallback"]["rows"], 3)
        self.assertEqual(groups["no_item_effects"]["rows"], 1)
        self.assertEqual(groups["all"]["socket_positions"], 6)
