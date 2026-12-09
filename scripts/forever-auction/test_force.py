from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from native_force import ITEM, PATCH, project, validate, checked_row


class ForceImbued(unittest.TestCase):
    def test_only_empty_original(self):
        with tempfile.TemporaryDirectory() as dest:
            root = Path(dest)
            with self.assertRaises(ValueError):
                validate(root,{"hands":0})
            (root/"FORCE-REVISION").write_text(PATCH+"\n")
            for original in ({},{"hands":19686},{"hands":ITEM}):
                with self.assertRaises(ValueError):
                    validate(root,original)
            validate(root,{"hands":0})

    def test_changed_armor_or_wrong_piece(self):
        catalog = SimpleNamespace(items={ITEM:{"id":ITEM}})
        for i in (ITEM,float(ITEM),13213,None):
            with self.assertRaises(ValueError):
                project(catalog,{"hands":i})
        self.assertEqual(catalog.items,{ITEM:{"id":ITEM}})

    def test_no_other_profile(self):
        for spec,engine,slot in [("warrior-fury","spec","hands"),("paladin-retribution","paladin","hands"),
                                 ("warrior-fury","spec","finger2")]:
            with self.assertRaisesRegex(ValueError,"Unverified Force Imbued trial"):
                checked_row(None,spec,engine,{slot:ITEM},slot,{},{"duration":10})
