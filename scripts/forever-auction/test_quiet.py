from types import SimpleNamespace
import unittest
from unittest.mock import patch

from market_jobs import demos
import native_quiet as quiet


class QuietRotations(unittest.TestCase):
    def test_domain_and_slots(self):
        rows = quiet.measurements()
        self.assertEqual(len(rows),23)
        self.assertEqual({i for _,i,_ in rows},quiet.ITEMS)
        self.assertFalse(quiet.MELEE & quiet.RANGED)
        for spec,i,slot in rows:
            self.assertIn(spec,demos())
            self.assertEqual(slot,"main_hand" if i in quiet.MELEE else "ranged" if i in quiet.RANGED else "off_hand")

    def test_changed_profile_item_and_encounter(self):
        for (spec,i,slot),record in quiet.measurements().items():
            for wrong_spec,wrong_slot in (("unknown",slot),(spec,"head")):
                with self.assertRaisesRegex(ValueError,"Unverified attack profile"):
                    quiet.checked_row(None,wrong_spec,"spec",{wrong_slot:i},wrong_slot,{},None)
            with self.assertRaisesRegex(ValueError,"Unverified attack profile"):
                quiet.checked_row(None,spec,"spec",{slot:i},slot,{},{"duration":10})
            with patch.object(quiet,"measurements",return_value={
                    (spec,i,slot):[record[0],record[1],quiet.digest({}),record[3]]}):
                with self.assertRaisesRegex(ValueError,"Changed attack item"):
                    quiet.checked_row(SimpleNamespace(items={i:{"id":i}}),spec,"spec",{slot:i},slot,{},
                                      demos()[spec]["encounter"])

    def test_measurement_integrity(self):
        quiet.measurements.cache_clear()
        with patch.object(quiet,"SHA","bad"):
            with self.assertRaisesRegex(ValueError,"Changed attack measurements"):
                quiet.measurements()
        self.assertEqual(len(quiet.measurements()),23)
