from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from market_jobs import demos
import native_cast_items as cast


class CastItems(unittest.TestCase):
    def test_build_marker(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            for i in cast.MARKERS:
                with self.assertRaisesRegex(ValueError,"Unverified caster build"):
                    cast.validate(root,i,{"trinket2":0})
            (root/"CASTER-REVISION").write_text(cast.PATCH)
            for i in cast.MARKERS:
                cast.validate(root,i,{"trinket2":0})
            (root/"CASTER-REVISION").write_text("wrong")
            with self.assertRaises(ValueError):
                cast.validate(root,17780,{})

    def test_changed_projection_and_target(self):
        self.assertEqual(set(cast.MARKERS),{11750,17780,22268})
        self.assertEqual(set(cast.RECORDS)-cast.MARKERS.keys(),{9449,11625,13515,22332,273817,274159})
        for i,r in cast.RECORDS.items():
            spec,slot=r["spec"],r["slot"]
            with self.assertRaisesRegex(ValueError,"Unverified effect profile"):
                cast.checked_row(None,spec,"spec",{slot:i},slot,{},{"duration":10})
            with patch.dict(r,trial=cast.digest({})):
                with self.assertRaisesRegex(ValueError,"Changed effect item"):
                    cast.checked_row(SimpleNamespace(items={i:{"id":i}}),spec,"spec",{slot:i},slot,{},
                                     demos()[spec]["encounter"])

    def test_cannot_reuse_another_slot(self):
        for i,r in cast.RECORDS.items():
            with self.assertRaisesRegex(ValueError,"Unverified effect profile"):
                cast.checked_row(None,r["spec"],"spec",{"neck":i},"neck",{},None)

    def test_requires_an_empty_baseline(self):
        for i in (274159,13515,22268):
            with self.assertRaisesRegex(ValueError,"Unverified caster baseline"):
                cast.validate(None,i,{cast.RECORDS[i]["slot"]:1})
