from copy import deepcopy
import unittest
from unittest.mock import patch

from native_dalrend import measurements, PARTS, prepare, transition
from variants import MarketCatalog

ITEMS = [{'expansion': 1,
  'handType': 3,
  'icon': 'inv_sword_40',
  'id': 12939,
  'name': "Dal'Rend's Tribal Guardian",
  'phase': 1,
  'quality': 3,
  'reqLvl': 58,
  'scalingOptions': {'0': {'ilvl': 63,
                           'randPropPoints': 15,
                           'stats': {'22': 7, '28': 100},
                           'unroundedDps': 41.49628,
                           'weaponDamageMax': 97,
                           'weaponDamageMin': 52}},
  'setId': 41,
  'setName': "Dal'Rend's Arms",
  'sources': [{'drop': {'difficulty': 1, 'npcId': 10429, 'zoneId': 1583}}],
  'type': 13,
  'weaponSpeed': 1.8,
  'weaponType': 9},
 {'expansion': 1,
  'handType': 1,
  'icon': 'inv_sword_43',
  'id': 12940,
  'name': "Dal'Rend's Sacred Charge",
  'phase': 1,
  'quality': 3,
  'reqLvl': 58,
  'scalingOptions': {'0': {'ilvl': 63,
                           'randPropPoints': 15,
                           'stats': {'0': 4, '18': 14},
                           'unroundedDps': 41.49628,
                           'weaponDamageMax': 151,
                           'weaponDamageMin': 81}},
  'setId': 41,
  'setName': "Dal'Rend's Arms",
  'sources': [{'drop': {'difficulty': 1, 'npcId': 10429, 'zoneId': 1583}}],
  'type': 13,
  'weaponSpeed': 2.8,
  'weaponType': 9}]


class DalRend(unittest.TestCase):
    def setUp(self):
        self.catalog = MarketCatalog(deepcopy(ITEMS) + [dict(id=11), dict(id=12)], [])
        self.start = {"main_hand":11, "off_hand":12}

    def test_bonus_only_on_completion(self):
        for incoming in [PARTS, {"main_hand":12940}, {"off_hand":12939}]:
            retained = {k:v for k,v in PARTS.items() if k not in incoming}
            before, evidence = transition(self.catalog, "warrior-fury", self.start | retained,
                                          self.start, incoming)
            self.assertEqual(before, self.start | retained)
            self.assertEqual(evidence["held"], list(retained.values()))
            self.assertEqual(evidence["changed"], list(incoming.values()))
            self.assertNotEqual(evidence["without"], evidence["after"])
            self.assertTrue(evidence["without"])
            if not retained:
                continue
            _, single = transition(self.catalog, "warrior-fury", self.start, self.start, incoming)
            self.assertIsNone(single["without"])
            self.assertEqual(single["after"], next(r["before"] for r in measurements()["rows"]
                             if r["held"] == list(incoming.values())))
        self.assertEqual(self.start, {"main_hand":11, "off_hand":12})

    def test_reject_wrong_class_member_or_scope(self):
        for spec in ("rogue-combat", "hunter-marksmanship", "mage-fire"):
            with self.assertRaises(ValueError):
                transition(self.catalog, spec, self.start, self.start, PARTS)
        for change in ({"main_hand":12939}, {"off_hand":12940}, PARTS | {"feet":11}):
            with self.assertRaises(ValueError):
                transition(self.catalog, "warrior-fury", self.start, self.start, change)
        for key in ("setId", "setName", "weaponSpeed", "sources"):
            with self.subTest(key=key), patch.dict(self.catalog.items[12939], {key:0}):
                with self.assertRaises(ValueError):
                    transition(self.catalog, "warrior-fury", self.start, self.start, PARTS)

    def test_reject_unmeasured_control_or_corrupt_table(self):
        _, evidence = transition(self.catalog, "warrior-fury", self.start, self.start, PARTS)
        with self.assertRaises(ValueError):
            prepare(None, self.catalog, "spec", {}, {}, evidence)
        measurements.cache_clear()
        with patch("pathlib.Path.read_bytes", return_value=b"{}"):
            with self.assertRaises(ValueError):
                measurements()
        self.assertEqual(len(measurements()["rows"]),10)
