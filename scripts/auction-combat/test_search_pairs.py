import copy
import unittest

from search_pairs import compare


class PairedSearch(unittest.TestCase):
    def cases(self):
        for i in range(5):
            for side in (i%2, 1-i%2):
                yield (side,dict(inputs="snapshot",prepare=dict(seconds=1,fights=20-side),
                      click=dict(samples="ordered",result="both",allFights=50,
                                 series={"25":2},totalSeconds=100+4*side)),
                       dict(cpu=42,peak=42000))

    def test_slow_but_correct(self):
        result = compare(self.cases())
        self.assertTrue(result["regression"])
        self.assertFalse(result["click"]["passed"])
        self.assertEqual(result["fights"],[70,69])
        self.assertEqual(result["requestsAfterClick"],2)

    def test_incomplete_or_reordered(self):
        cases = list(self.cases())
        for bad in (cases[:-1], cases+cases[:1], cases[1:]+cases[:1], list(reversed(cases))):
            with self.assertRaises(ValueError):
                compare(bad)

    def test_reject_drift(self):
        for field in ("inputs","samples","result","series","allFights","fights"):
            cases = copy.deepcopy(list(self.cases()))
            row = cases[-1][1]
            record = row if field=="inputs" else row["prepare" if field=="fights" else "click"]
            record[field] = 900
            with self.assertRaises(ValueError):
                compare(cases)
