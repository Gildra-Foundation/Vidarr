import unittest

from measure_gear_pairs import REFERENCE, trials, validate_pairs


class DirectPairs(unittest.TestCase):
    def test_paired_winners_match_the_stored_independent_confirmations(self):
        for name, _, realm, mode, trial, _ in trials():
            if mode != "paired":
                continue
            with self.subTest(realm=realm, trial=trial):
                data = (REFERENCE.parent / "pairs" / name).read_bytes()
                archive = (REFERENCE / f"{realm}-confirm-{trial}.tsv").read_bytes()
                self.assertEqual(validate_pairs(data, archive), (False, True))

    def test_direct_pair_integrity_and_refinement_policy(self):
        archive = (REFERENCE / "3676-confirm-1.tsv").read_bytes()
        rows = (REFERENCE.parent / "pairs/3676-paired-1.tsv").read_text().splitlines()
        for row, col, wrong in [
            (2, -3, "187"),
            (7, -1, "1"),
            (8, -3, "194"),
            (8, -2, "-0.1"),
            (8, -1, "nan"),
            (8, -1, "0.09"),  # still feasible but now refinement is missing
            (8, 7, "500"),
            (8, 12, "56"),
        ]:
            with self.subTest(row=row, col=col):
                values = rows[row].split("\t")
                values[col] = wrong
                bad = rows.copy()
                bad[row] = "\t".join(values)
                with self.assertRaises(ValueError):
                    validate_pairs("\n".join(bad).encode(), archive)
        with self.assertRaises(ValueError):
            validate_pairs("\n".join(rows[:-1]).encode(), archive)
