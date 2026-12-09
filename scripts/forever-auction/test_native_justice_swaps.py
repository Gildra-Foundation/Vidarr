from copy import deepcopy
from types import SimpleNamespace
import unittest

from market_jobs import demos
from native_justice_swaps import measurements, starting_gear


class JusticeSwaps(unittest.TestCase):
    def setUp(self):
        self.spec = "warrior-fury"
        self.gear = dict(trinket1=11815, trinket2=13965, head=123)
        self.player = SimpleNamespace(request=deepcopy(demos()[self.spec]))

    def test_domain_and_pairs(self):
        table = measurements()
        domain = {(spec, slot, old)
                  for spec in ("rogue-combat", "warrior-fury", "paladin-retribution")
                  for slot in ("trinket1", "trinket2") for old in (0, 273298, 274615)}
        self.assertEqual(set(table), domain)
        for key in domain:
            spec, slot, old = key
            other = "trinket2" if slot == "trinket1" else "trinket1"
            swap = {"oldItem": {"id": old} if old else {}}
            gear = starting_gear(spec, self.gear, slot, swap, self.player)
            self.assertEqual(gear, {slot: old, other: 13965, "head": 123})
            self.assertEqual(self.gear["trinket1"], 11815)
            self.assertNotEqual(table[key][-1], table[key][-2])

    def test_reject_other_contexts(self):
        for old in ({"id": 0}, {"id": 11815}, {"id": 273298, "enchant": 1}, {"id": 13965}):
            with self.assertRaises(ValueError):
                starting_gear(self.spec, self.gear, "trinket1", {"oldItem": old}, self.player)
        for spec, slot in (("mage-fire", "trinket1"), (self.spec, "finger1")):
            with self.assertRaises(ValueError):
                starting_gear(spec, self.gear, slot, {"oldItem": {}}, self.player)
        for change in ({"trinket1": 0}, {"trinket2": 11815}):
            with self.assertRaises(ValueError):
                starting_gear(self.spec, self.gear | change, "trinket1", {"oldItem": {}}, self.player)
        self.player.request["encounter"]["duration"] += 1
        with self.assertRaises(ValueError):
            starting_gear(self.spec, self.gear, "trinket1", {"oldItem": {}}, self.player)
