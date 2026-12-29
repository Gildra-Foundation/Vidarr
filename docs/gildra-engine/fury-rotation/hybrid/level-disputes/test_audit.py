import unittest

from summarize import ENGINE, LIMIT, check_rules, inputs, reconcile, source


class CheckTampering(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.tables = inputs()

    def test_duplicate_lot(self):
        with self.assertRaises(AssertionError):
            reconcile([self.rows[0], *self.rows], self.tables)

    def test_missing_lot(self):
        with self.assertRaises(AssertionError):
            reconcile(self.rows[1:], self.tables)

    def test_extra_at_limit(self):
        lot = next(r for r in self.rows if r["table"] == "extra")
        with self.assertRaises(AssertionError):
            reconcile(
                [dict(r, copper=str(LIMIT)) if r is lot else r for r in self.rows],
                self.tables,
            )

    def test_invalid_key_index(self):
        with self.assertRaises(AssertionError):
            reconcile([dict(self.rows[0], key="-1"), *self.rows[1:]], self.tables)

    def test_one_wrong_profile(self):
        lot = next(r for r in self.rows if r["table"] == "extra" and r["elf"] == "head")
        rows = [r if r is not lot else dict(r, elf="ineligible") for r in self.rows]
        with self.assertRaises(AssertionError):
            reconcile(rows, self.tables)

    def test_false_curve_agreement(self):
        rule = source(ENGINE / "fury-levels-m92-sources.json")["12.1.0.69587"]
        lot = next(
            r
            for r in self.rows
            if r["table"] == "base"
            and r["elf"] == "head"
            and r["addon"] == r["without_cap"]
        )
        entry = self.tables["base"][int(lot["key"])]
        self.assertEqual(check_rules(rule, entry, lot)[0], "cap")
        with self.assertRaises(AssertionError):
            check_rules(rule, entry, dict(lot, addon="1", without_cap="1"))


if __name__ == "__main__":
    unittest.main()
