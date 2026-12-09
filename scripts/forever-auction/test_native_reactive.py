import unittest
from types import SimpleNamespace
from unittest.mock import patch

from market_jobs import demos
import native_reactive as reactive


class IncomingTests(unittest.TestCase):
    def test_exact_placements(self):
        rows = reactive.measurements()
        self.assertEqual(len(rows),5)
        self.assertNotIn(("warrior-fury",18326,"hands"),rows)
        for (spec,i,slot),checks in rows.items():
            self.assertEqual(slot,{18326:"hands",276742:"waist",274651:"chest"}[i])
            self.assertEqual(len(checks),3)
            for value in checks:
                self.assertRegex(value,"^[a-f0-9]{64}$")
            with self.assertRaises(ValueError):
                reactive.checked_row(None,spec,"spec",{slot:i},slot,{},demos()[spec]["encounter"])

    def test_tanks_and_modified_encounters_are_excluded(self):
        for spec in ("paladin-retribution","warrior-fury"):
            q = demos()[spec]
            reactive.validate_request(q)
            reactive.validate_request(q | {"raid":q["raid"] | {"tanks":[]}})
            for tanks in ([dict(type="Player",index=0)],[{}],None,"",False):
                with self.assertRaises(ValueError):
                    reactive.validate_request(q | {"raid":q["raid"] | {"tanks":tanks}})
            with self.assertRaises(ValueError):
                reactive.validate_request(q | {"encounter":q["encounter"] | {"duration":90}})

    def test_reject_content_changes_and_lookalikes(self):
        for i in [*reactive.ITEMS,7726]:
            catalog = SimpleNamespace(items={i:{"itemEffects":[{"buffId":1308777,"proc":{}}]}})
            with self.assertRaises(ValueError):
                reactive.project(catalog,i,"spec","warrior-fury","waist",{"waist":i})

    def test_changed_table(self):
        reactive.measurements.cache_clear()
        with patch.object(reactive,"SHA256","invalid"),self.assertRaises(ValueError):
            reactive.measurements()
