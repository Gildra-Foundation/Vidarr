"""Check the exact set of purchase and confirmation streams covered by the audit."""

import json
import unittest
from .model_warnings import ROOT, SEEDS, read


class ModelWarningsTest(unittest.TestCase):
    def test_native_reports(self):
        for name in SEEDS:
            with self.subTest(name=name):
                data, jobs, digest = read(name)
                audit = json.loads((ROOT / f"warnings_{name}.json").read_bytes())
                self.assertEqual(audit["source"], digest)
                self.assertEqual(
                    [(i, n) for i, n, _ in audit["rows"]],
                    [(j["i"], j["n"]) for j in jobs],
                )
                self.assertEqual(len(set((j["i"], j["n"]) for j in jobs)), len(jobs))
                self.assertEqual(len(data["rows"]), 266)
                self.assertEqual(len(audit["catalog"]), 1)
                level, message = audit["catalog"][0]
                self.assertEqual(level, "implementation_not_yet_verified")
                self.assertIn("Rune of Unleashed Fire", message)
                self.assertTrue(all(w == [0] for _, _, w in audit["rows"]))
