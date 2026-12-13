import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest

from market_jobs import demos
from native_lash import ITEM, PATCH, checked_row, project, validate


class FlameLash(unittest.TestCase):
    def test_build(self):
        with tempfile.TemporaryDirectory() as dest:
            root = Path(dest)
            with self.assertRaises(ValueError):
                validate(root)
            marker = root/"LASH-REVISION"
            marker.write_text("0"*64)
            with self.assertRaises(ValueError):
                validate(root)
            marker.write_text(PATCH+"\n")
            validate(root)

    def test_gate(self):
        target = demos()["rogue-combat"]["encounter"]
        for spec,slot,encounter in [
                ("warrior-fury","trinket2",target),("rogue-combat","trinket1",target),
                ("rogue-combat","trinket2",target | {"targets":[target["targets"][0] | {"creatureFamily":10}]}),
                ]:
            with self.assertRaisesRegex(ValueError,"Unverified Flame Lash scope"):
                checked_row(None,spec,"spec",{slot:ITEM},slot,{},encounter)

        with self.assertRaisesRegex(ValueError,"Unverified Flame Lash trial"):
            checked_row(None,"rogue-combat","spec",{"trinket2":ITEM},"trinket2",{},target)

    def test_changed_item_or_duplicate(self):
        item = SimpleNamespace(items={ITEM:{"id":ITEM}})
        with self.assertRaisesRegex(ValueError,"Unexpected Flame Lash item"):
            project(item,{"trinket2":ITEM},"trinket2")
        for gear in ({"trinket1":ITEM,"trinket2":ITEM},{"trinket2":float(ITEM)},{"trinket2":13213}):
            with self.assertRaisesRegex(ValueError,"Invalid unique trinket"):
                project(None,gear,"trinket2")

    def test_detector_rejects_spurious_proc_frequency_and_flat_damage(self):
        from verify_flame_lash import summarize
        rolls = [{"damage":10,"threat":9,"hits":1400,"crits":10*(140**2+28**2/3)},
                 {"casts":10,"hits":9,"misses":1,"crits":1,"damage":1330}]
        self.assertEqual(summarize([rolls]*750)["meanRaw"],140)
        for override in ({"damage":20},{"crits":10*140**2}):
            with self.assertRaises(ValueError):
                summarize([[rolls[0]|override,rolls[1]]]*750)
