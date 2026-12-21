import unittest
from unittest.mock import patch

import native_dire_offhand as dire


class DireOffhandTests(unittest.TestCase):
    def test_exact_domain(self):
        rows = dire.measurements()
        self.assertEqual(set(rows),{(18392,None),(18463,None),(18310,3),(18310,4)})
        for record in rows.values():
            self.assertEqual(record["spec"],"hunter-marksmanship")
            self.assertEqual((record["starts"],record["attempts"]),(750,0))
            self.assertEqual(record["after"],record["restored"])

    def test_conditional_stats(self):
        rows = dire.measurements()
        self.assertEqual(rows[18310,3]["stats"],dict(agility=5,attackPower=18))
        self.assertEqual(rows[18310,4]["stats"],dict(agility=5,attackPower=36))
        self.assertNotEqual(rows[18310,3]["encounter"],rows[18310,4]["encounter"])

    def test_unmeasured_context(self):
        for ident,target,main in ((18392.0,None,18838),(18392,4,18838),(18310,1,18838),(18463,None,0),(18392,None,6220)):
            with self.assertRaisesRegex(ValueError,"loadout"):
                dire.project(None,ident,target,dict(main_hand=main,off_hand=ident))

    def test_changed_encounter(self):
        for ident,target in dire.CASES:
            with self.assertRaisesRegex(ValueError,"control"):
                dire.checked_row(None,ident,target,{},None,None,{})

    def test_table_integrity(self):
        dire.measurements.cache_clear()
        with patch.object(dire,"SHA256","bad"),self.assertRaisesRegex(ValueError,"controls"):
            dire.measurements()
