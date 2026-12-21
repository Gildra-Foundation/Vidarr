import json
import unittest

from native_regen import TABLE, check, decode, measurements, verify
from calibrate import digest


class HealthControls(unittest.TestCase):
    def test_scope(self):
        rows = measurements()
        self.assertIn(("hunter-marksmanship", 276734, "finger1"), rows)
        self.assertIn(("warrior-fury", 276734, "finger2"), rows)
        self.assertNotIn(("warlock-destruction", 273039, "waist"), rows)
        self.assertFalse(any(i in (1447, 18353) for _, i, _ in rows))
        self.assertEqual(len(rows), len(json.loads(TABLE.read_bytes())["rows"]))
        self.assertEqual(len({spec for spec, _, _ in rows}), 8)
        for record in rows.values():
            self.assertEqual(len(record), 4)
            for value in record:
                self.assertRegex(value, r"^[0-9a-f]{64}$")

    def test_plate_shoulders(self):
        rows = measurements()
        for spec in ("paladin-retribution", "warrior-fury"):
            for ident in (6461, 7684, 9476):
                self.assertIn((spec, ident, "shoulders"), rows)
        self.assertEqual({(s, k) for s, i, k in rows if i == 9476},
                         {("paladin-retribution", "shoulders"), ("warrior-fury", "shoulders")})

    def test_table_integrity(self):
        raw = TABLE.read_bytes()
        for key in (b"native", b"catalog", b"reference", b"rows"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                decode(raw.replace(key, b"changed", 1))

    def test_unmeasured_profiles(self):
        for slot in ("finger1", "head"):
            for ident in (276734, 276734.0, True, 1447):
                with self.subTest(slot=slot, ident=ident), self.assertRaises(ValueError):
                    check("hunter-marksmanship", ident, slot, {"id":ident}, {"seed":1})

    def test_score_changes(self):
        result = {"scores":[400, 450], "stats":{"intellect":10}}
        verify(result, digest(result))
        for changed in ({"scores":[400,451]}, {"stats":{}}, {"unresolved":[1]}):
            with self.subTest(change=changed), self.assertRaises(ValueError):
                verify(result | changed, digest(result))
