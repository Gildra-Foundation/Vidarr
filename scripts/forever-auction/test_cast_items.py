from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from market_jobs import demos
import native_cast_items as cast


class CastItems(unittest.TestCase):
    def test_active_rotation_is_never_accepted_as_stat_only(self):
        from verify_item_activation import alternate, FURY
        request = demos()[FURY]
        def player(q):
            return q["raid"]["parties"][0]["players"][0]
        self.assertEqual(cast.NO_USE, {3456,9492,11808,13353,13382})
        for i in cast.NO_USE:
            cast.validate_rotation(i,player(request))
            for invalid in ({},player(alternate(request,FURY))):
                with self.assertRaisesRegex(ValueError,"Unverified item activation"):
                    cast.validate_rotation(i,invalid)

    def test_build_marker(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            for i in cast.MARKERS:
                with self.assertRaisesRegex(ValueError,"Unverified caster build"):
                    cast.validate(root,i,{"trinket2":0,"head":0,"waist":0})
            (root/"CASTER-REVISION").write_text(cast.PATCH)
            for value in (None, "wrong"):
                if value:
                    (root/"EYE-REVISION").write_text(value)
                with self.assertRaisesRegex(ValueError, "Unverified Eye build"):
                    cast.validate(root,273840,{"trinket2":0})
            (root/"EYE-REVISION").write_text(cast.EYE_PATCH)
            for i in cast.MARKERS:
                cast.validate(root,i,{"trinket2":0,"head":0,"waist":0})
            (root/"CASTER-REVISION").write_text("wrong")
            with self.assertRaises(ValueError):
                cast.validate(root,17780,{})

    def test_changed_projection_and_target(self):
        self.assertEqual(set(cast.MARKERS),{11750,17780,22268,13937,280071,274609,280032,273840})
        self.assertEqual(set(cast.RECORDS)-cast.MARKERS.keys(),{9449,11625,13515,22332,273817,274159,9419,10844,18082,18396,273003,273041,5198,18354,276743,3456,9492,11808,13353,13382})
        for i,r in cast.RECORDS.items():
            spec,slot=r["spec"],r["slot"]
            with self.assertRaisesRegex(ValueError,"Unverified effect profile"):
                cast.checked_row(None,spec,"spec",{slot:i},slot,{},{"duration":10})
            with patch.dict(r,trial=cast.digest({})):
                with self.assertRaisesRegex(ValueError,"Changed effect item"):
                    cast.checked_row(SimpleNamespace(items={i:{"id":i}}),spec,"spec",{slot:i},slot,{},
                                     demos()[spec]["encounter"])

    def test_cannot_reuse_another_slot(self):
        for i,r in cast.RECORDS.items():
            with self.assertRaisesRegex(ValueError,"Unverified effect profile"):
                cast.checked_row(None,r["spec"],"spec",{"neck":i},"neck",{},None)

    def test_requires_an_empty_baseline(self):
        for i in cast.VACANT:
            with self.assertRaisesRegex(ValueError,"Unverified caster baseline"):
                cast.validate(None,i,{cast.RECORDS[i]["slot"]:1})

    def test_patch_matches_release_gate(self):
        import hashlib
        self.assertEqual(hashlib.sha256(Path(__file__).with_name("caster.patch").read_bytes()).hexdigest(),
                         cast.PATCH)

    def test_burn_requires_a_landed_cast_and_five_ticks(self):
        from verify_timed_items import counters
        strike = dict(casts=1, hits=1, misses=0, damage=100)
        burn = dict(hits=5, damage=225)
        rows = [[None, None, None, None, strike, burn]] * 750
        self.assertEqual(counters(274609, rows), 750 * 325)
        for hits in (4, 6):
            with self.assertRaises(ValueError):
                counters(274609, rows[:-1] + [[None]*4 + [strike, burn | dict(hits=hits)]])
        with self.assertRaises(ValueError):
            counters(274609, rows[:-1] + [[None]*4 + [strike | dict(hits=0, misses=1), burn]])

    def test_shocks_cannot_all_land_on_target(self):
        from verify_timed_items import counters
        meter = dict(casts=80, hits=12)
        shock = dict(casts=9, hits=8, misses=1, damage=480)
        rows = [[None, None, meter, shock, None, None]] * 750
        self.assertEqual(counters(280032, rows), 750*480)
        with self.assertRaises(ValueError):
            counters(280032, [[None, None, meter, shock | dict(casts=12, hits=11), None, None]]*750)

    def test_flamebreak_must_expire(self):
        from verify_timed_items import counters
        with self.assertRaises(ValueError):
            counters(280071, [[None, dict(casts=1, hits=0), None, None, None, None]]*750)

    def test_collar_requires_the_measured_pet(self):
        for pet in (None, "Imp", "Felhunter", "Voidwalker"):
            with self.assertRaisesRegex(ValueError, "Unverified pet"):
                cast.validate_pet(18354, {"warlock":{"options":{"classOptions":{"summon":pet}}}})
        cast.validate_pet(18354, {"warlock":{"options":{"classOptions":{"summon":"Succubus"}}}})
        cast.validate_pet(5198, {})


class EquippedUseTest(unittest.TestCase):
    def test_exact_equipped_item_or_no_override(self):
        from native_loot import equipped_use_item
        for ident in cast.NO_USE:
            change = dict(oldItem={"id":ident},item={"id":11729})
            self.assertEqual(equipped_use_item([change]),ident)
            for replacements in ([change,dict(oldItem={},item={"id":11728})],
                                 [change|dict(oldItem={"id":ident,"enchant":123})],
                                 [change|dict(item={"id":ident})]):
                with self.assertRaisesRegex(ValueError,"Unverified on-use replacement"):
                    equipped_use_item(replacements)
        for old in ({},{"id":12640}):
            self.assertIsNone(equipped_use_item([dict(oldItem=old,item={"id":11729})]))
