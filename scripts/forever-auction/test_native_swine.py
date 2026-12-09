from copy import deepcopy
import unittest
from unittest.mock import patch

from market_jobs import demos
import native_swine as gloves
from verify_swine_search import SPECS


class FamilyControl(unittest.TestCase):
    def test_domain_and_hash(self):
        rows = gloves.measurements()
        self.assertEqual(set(rows),set(SPECS))
        self.assertEqual(len({r["item"] for r in rows.values()}),1)
        self.assertEqual(len({r["trial"] for r in rows.values()}),6)
        gloves.measurements.cache_clear()
        with patch.object(gloves,"SHA256","bad"),self.assertRaises(ValueError):
            gloves.measurements()

    def test_no_extrapolation_to_swine_or_other_beasts(self):
        for spec in SPECS:
            encounter = deepcopy(demos()[spec]["encounter"])
            engine = "paladin" if spec=="paladin-retribution" else "spec"
            # Override only the trial digest so the encounter check is exercised in isolation.
            record = gloves.measurements()[spec] | {"trial":gloves.digest({})}
            with patch.object(gloves,"measurements",return_value={spec:record}):
                for family in (0,7):
                    encounter["targets"][0].update(mobType="MobTypeBeast",creatureFamily=family)
                    with self.assertRaises(ValueError):
                        gloves.checked_row(None,spec,engine,{"hands":10760},"hands",{},encounter)

    def test_modified_trial_and_other_slots(self):
        for spec in SPECS:
            for slot in ("hands","wrist"):
                with self.assertRaises(ValueError):
                    gloves.checked_row(None,spec,"spec",{slot:10760},slot,{},demos()[spec]["encounter"])
