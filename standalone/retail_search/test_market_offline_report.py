import unittest

from .market_offline_report import check


class OfflineReportTest(unittest.TestCase):
    def setUp(self):
        self.req = "72 eu.fury-warrior key 25300 12 1695 0 0 0 1 77".split()
        self.native = (
            self.req[:3]
            + ["native_resolved", "1"]
            + self.req[3:]
            + "1 2 2 15 13 0".split()
            + ["0"] * 66
        )
        self.levels = (
            self.req[1:3]
            + "native_resolved 1 25 2 2 15 13 0".split()
            + ["-"] * 5
            + self.req[3:6]
            + ["0", "77"]
        )
        self.answer = (
            self.req[:3]
            + "stats 1 25 2 2 15 13 0".split()
            + ["0"] * 46
            + "0 0 1.8 0 0.20182".split()
        )
        self.weapons = {("key", "25300"): (0, 0, 1.8, 0, 0.20182)}

    def audit(self):
        return check(self.req, self.answer, self.native, self.levels, self.weapons)

    def test_rounding_keeps_combat_damage(self):
        self.assertEqual(self.audit(), "rounded")
        self.answer[-1] = "0.20183"
        with self.assertRaisesRegex(ValueError, "M53"):
            self.audit()

    def test_last_applied_field(self):
        self.answer[56] = "1"
        with self.assertRaisesRegex(ValueError, "attribute"):
            self.audit()

    def test_wrong_bonus(self):
        self.levels[-1] = "78"
        with self.assertRaisesRegex(ValueError, "identity"):
            self.audit()

    def test_signed_level(self):
        self.native[3:5] = self.levels[2:4] = ["invalid_level", str(2**32 - 1)]
        self.answer[3:] = ["fallback", "OutOfRange(-1)"]
        self.assertEqual(self.audit(), "invalid")
        self.answer[-1] = "OutOfRange(0)"
        with self.assertRaisesRegex(ValueError, "signed"):
            self.audit()

    def test_only_known_missing_tuning(self):
        self.native[3] = self.levels[2] = "native_error"
        self.answer[3:] = ["fallback", "UnknownTuning"]
        with self.assertRaisesRegex(ValueError, "unexplained"):
            self.audit()
        self.req[5] = self.native[7] = self.levels[17] = "6919"
        self.assertEqual(self.audit(), "tuning")
