from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import native_axes as axes


class AxeChecks(unittest.TestCase):
    def test_exact_profiles_and_placements(self):
        rows = axes.measurements()
        plain = {(s,i,slot) for s,i,slot in rows if i in axes.PLAIN}
        self.assertEqual(plain,{("rogue-combat",i,slot) for i in axes.PLAIN for slot in
                               (["main_hand"] if i==270256 else ["main_hand","off_hand"])})
        self.assertEqual(len(rows),18)
        self.assertEqual({s for s,i,_ in rows if i==274290},{"warrior-fury"})
        self.assertEqual({s for s,i,_ in rows if i==11702},
                         {"hunter-marksmanship","rogue-combat","shaman-elemental","warrior-fury"})

    def test_rejects_unmeasured_slots_and_profiles(self):
        for spec,i,slot in (("rogue-combat",270256,"off_hand"),("rogue-combat",273046,"main_hand"),
                            ("mage-fire",11702,"main_hand"),("warrior-fury",274290,"main_hand")):
            with self.assertRaisesRegex(ValueError,"Unverified axe"):
                axes.checked_row(None,spec,"spec",{slot:i},slot,{}, {})
        self.assertFalse(axes.applies("warrior-fury",1292))
        self.assertTrue(axes.applies("rogue-combat",1292))

    def test_requires_matching_rogue_build(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            for value in (None,"0"*64,axes.AXE):
                if value:
                    (folder/"AXE-REVISION").write_text(value+"\n")
                if value==axes.AXE:
                    axes.validate(folder,"rogue-combat")
                else:
                    with self.assertRaisesRegex(ValueError,"Missing rogue"):
                        axes.validate(folder,"rogue-combat")
            self.assertEqual(axes.hashlib.sha256(Path(axes.__file__).with_name("rogue-axe.patch").read_bytes()).hexdigest(),
                             axes.AXE)

    def test_rejects_modified_measurement_table(self):
        axes.measurements.cache_clear()
        with patch.object(axes,"SHA","0"*64):
            with self.assertRaisesRegex(ValueError,"Changed axe measurements"):
                axes.measurements()
        self.assertEqual(len(axes.measurements()),18)
