from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import native_second_wind as wind
from verify_native_wind import events


class NativeWind(unittest.TestCase):
    def test_timing(self):
        fight = "start 3 370 1000\n" + "".join(
            f"tick {4+i} {370+63*i} {433+63*i} 1000\n" for i in range(10))
        self.assertEqual(events(fight*750)["actual"], 472500)
        for wrong in ("start 3 371 1000", "tick 4 200 263 1000", "start 1 0 1000\ntick 1 0 63 1000",
                      "start 1 0 1000\ntick 2 0 30 1000", fight*749):
            with self.assertRaises(ValueError):
                events(wrong)

    def test_shared_or_occupied(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            gear = dict(trinket1=11832, trinket2=0)
            catalog = SimpleNamespace(items={11832: {}})
            with self.assertRaises(ValueError):
                wind.validate(root, gear, gear, catalog)
            (root/"MANA-REVISION").write_text(wind.PATCH)
            wind.validate(root, gear, gear, catalog)
            for a,b in [(gear, gear | dict(trinket2=11832)), (gear | dict(trinket2=11832), gear)]:
                with self.assertRaises(ValueError):
                    wind.validate(root, a, b, catalog)
            catalog.items[11832]["itemEffects"] = [dict(onUse=dict(categoryId=2554))]
            with self.assertRaises(ValueError):
                wind.validate(root, gear, gear, catalog)

    def test_only_measured_profiles(self):
        self.assertEqual(set(wind.measurements()), set(wind.SPECS))
        for spec in wind.SPECS:
            row = wind.measurements()[spec]
            self.assertEqual(row["events"], 7500)
            self.assertEqual(row["after"], row["diagnostic"])
            self.assertEqual(row["after"], row["injected"])
            with self.assertRaises(ValueError):
                wind.checked_row(None, spec, "spec", {}, "trinket2", {}, {"areaTypes":[2]})
        wind.measurements.cache_clear()
        with patch.object(wind, "SHA256", "bad"), self.assertRaises(ValueError):
            wind.measurements()
