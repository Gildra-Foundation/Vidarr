import unittest

from measure_gear_selection import MARKETS, cases, eligible, rounds


class GearSelectionReport(unittest.TestCase):
    def setUp(self):
        self.name, _, self.realm, _, self.trial, self.seed = next(
            row for row in cases() if row[3] == "confirm"
        )
        self.folder = MARKETS[self.realm][0].parent.parent / "gear-selection/runs"
        self.data = (self.folder / self.name).read_bytes()
        self.carts = eligible(self.realm)

    def verify(self, data, mode="confirm"):
        return rounds(data, self.realm, self.seed, self.trial, mode, self.carts)

    def test_confirm_requires_the_same_six_inputs_in_independent_groups(self):
        self.assertEqual(len(self.verify(self.data)), 6)
        lines = self.data.decode().splitlines()
        start = next(i for i, line in enumerate(lines) if line.startswith("refined\t"))
        for bad in (lines[:start], lines[:-1], lines + lines[-1:], lines[::-1]):
            with self.assertRaises(ValueError):
                self.verify("\n".join(bad).encode())
        for row, col, value in [
            (start, -2, str(self.seed)),
            (start, -1, "4096"),
            (start, 7, "nan"),
            (start, 3, "999999"),
            (start, 11, "0"),
            (2, 6, "0"),
            (2, -2, str(self.seed)),
            (start - 1, -2, "0"),
        ]:
            fields = lines[row].split("\t")
            fields[col] = value
            bad = lines.copy()
            bad[row] = "\t".join(fields)
            with self.subTest(row=row, col=col), self.assertRaises(ValueError):
                self.verify("\n".join(bad).encode())

    def test_adaptive_checks_exactly_when_pilot_bands_overlap(self):
        for name, _, realm, mode, trial, seed in cases():
            if mode != "adaptive":
                continue
            with self.subTest(realm=realm, trial=trial):
                data = (self.folder / name).read_bytes()
                carts = eligible(realm)
                result = rounds(data, realm, seed, trial, mode, carts)
                if result:
                    bad = data.split(b"refined\t", 1)[0]
                else:
                    bad = (
                        self.folder / name.replace("adaptive", "confirm")
                    ).read_bytes()
                with self.assertRaises(ValueError):
                    rounds(bad, realm, seed, trial, mode, carts)
