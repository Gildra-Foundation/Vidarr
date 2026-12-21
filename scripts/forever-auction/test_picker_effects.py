import json
import unittest

from inventory import WOWSIMS
from picker_effects import OUTPUT, review
from variants import CATALOG_SHA256


class PickerEffects(unittest.TestCase):
    def test_pinned_ids(self):
        doc = json.loads(OUTPUT.read_bytes())
        self.assertEqual((doc["catalog"], doc["engine"]), (CATALOG_SHA256, WOWSIMS))
        ids = doc["unverified"]
        self.assertEqual(len(ids), 496)
        self.assertEqual(ids, sorted(set(ids)))
        self.assertTrue(all(type(n) is int and n > 0 for n in ids))
        self.assertTrue({3748, 9492, 6723, 13515, 18396}.issubset(ids))
        self.assertTrue({1447, 3078, 13960}.isdisjoint(ids))

    def test_reject_incomplete_or_changed_registry(self):
        ids = list(range(1, 895))
        flags = {str(n): False for n in ids}
        for data in ({}, flags | {"1": 0}, flags | {"0": True}, flags):
            with self.assertRaises(ValueError):
                review(ids, data)
