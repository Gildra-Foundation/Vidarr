from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from native_relics import ITEMS, TOTEM, measurements, project, validate
from player_gear import Worn


class RelicTest(unittest.TestCase):
    def test_domain(self):
        rows = measurements()
        self.assertEqual(set(rows),{22397,23198,22400,23201,22395})
        self.assertTrue(all(len(r)==4 and all(len(x)==64 for x in r) for r in rows.values()))
        self.assertEqual(ITEMS[TOTEM][:2],("shaman-elemental","Totem"))

    def test_changed_catalog_or_spec(self):
        for i,(spec,kind,_) in ITEMS.items():
            engine = "paladin" if kind=="Libram" else "spec"
            fake = SimpleNamespace(items={i:dict(id=i,stats={"intellect":1})})
            with self.assertRaises(ValueError):
                project(fake,i,spec,engine)
            with self.assertRaises(ValueError):
                project(fake,i,"rogue-combat",engine)
        for i in (0,22395.0,True,23203):
            with self.assertRaises(ValueError):
                project(None,i,"shaman-elemental","spec")

    def test_slot_and_profile_isolation(self):
        with TemporaryDirectory() as tmp:
            bundle = Path(tmp)
            marker = bundle/"RELIC-REVISION"
            p = SimpleNamespace(original=[Worn()]*17, request={"raid":{}})
            with self.assertRaises(ValueError):
                validate(bundle,p,{},16)
            marker.write_text("changed")
            with self.assertRaises(ValueError):
                validate(bundle,p,{},16)
            marker.write_text("38d7768a3109e77b32323191bf62f9af207b68a117af32df3b94a05c84f439a7")
            validate(bundle,p,{},16)
            for original,slot in (({},15),({"ranged":111},16)):
                with self.assertRaises(ValueError):
                    validate(bundle,p,original,slot)
            p.request["raid"]["tanks"] = [{}]
            with self.assertRaises(ValueError):
                validate(bundle,p,{},16)
            p.request["raid"].clear()
            p.original[16] = Worn(23203)
            with self.assertRaises(ValueError):
                validate(bundle,p,{},16)
