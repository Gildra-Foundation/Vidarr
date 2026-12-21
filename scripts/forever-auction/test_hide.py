from types import SimpleNamespace
import unittest
from unittest.mock import patch

from market_jobs import demos
import native_reactive as reactive


class DefensiveDrops(unittest.TestCase):
    def test_exact_profiles(self):
        expected = {(spec,6629,"back") for spec in demos()} | {("warrior-fury",6907,"chest")}
        self.assertEqual(set(reactive.measurements(hide=True)),expected)
        for spec in set(demos())-{"warrior-fury"}:
            with self.assertRaisesRegex(ValueError,"Unverified incoming hit profile"):
                reactive.checked_row(None,spec,"spec",{"chest":6907},"chest",{},demos()[spec]["encounter"])

    def test_hash_and_slot(self):
        for i,slot in ((6907,"chest"),(6629,"back")):
            with self.assertRaisesRegex(ValueError,"Unreviewed incoming hit effect"):
                reactive.project(SimpleNamespace(items={i:{"id":i}}),i,"spec","warrior-fury",slot,{slot:i})
            with self.assertRaisesRegex(ValueError,"Unverified incoming hit profile"):
                reactive.checked_row(None,"warrior-fury","spec",{"head":i},"head",{},None)
        reactive.measurements.cache_clear()
        with patch.object(reactive,"HIDE_SHA","bad"):
            with self.assertRaisesRegex(ValueError,"Changed incoming-hit measurements"):
                reactive.measurements(hide=True)
            self.assertEqual(len(reactive.measurements(True)),39)
