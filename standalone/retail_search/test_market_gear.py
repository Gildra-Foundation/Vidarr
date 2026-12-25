import unittest

from .market_gear import compare


class GearTest(unittest.TestCase):
    def setUp(self):
        self.req = "72 eu.fury-warrior key 456 90 0 0 0 0 0".split()
        self.base = "72 eu.fury-warrior key stats 90 80 4 4 1 5 10" + " 0" * 46
        self.ref = "eu.fury-warrior key 456 native_resolved 1 2 0 0 14 0 0 1 10 1 45 1 0 -1 -1".split()
        self.answer = self.base + " gear 1 2 0 0 14 0 0 1 45 1 0 -1 -1"

    def test_handler_count_is_native_only(self):
        result = compare(self.req, self.base, self.ref, self.answer)
        self.assertEqual(result["native_handlers"], 1)
        self.assertEqual(result["records"], 1)
        self.assertEqual(result["socketed"], 1)

    def test_mismatch(self):
        for index in (2, 4, 5, 6, 7, 8, 11, 12, 14, 15, 16, 17, 18):
            with self.subTest(index=index), self.assertRaises(ValueError):
                altered = self.ref.copy()
                altered[index] = "999"
                compare(self.req, self.base, altered, self.answer)

    def test_fallback_has_no_gear(self):
        line = "72 eu.fury-warrior key fallback UnknownTuning"
        ref = self.ref[:3] + ["native_error"]
        self.assertEqual(compare(self.req, line, ref, line)["fallback"], 1)
        with self.assertRaises(ValueError):
            compare(self.req, line, ref, line + " gear 0")
