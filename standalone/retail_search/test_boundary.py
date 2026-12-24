"""A cheaper tied purchase remains distinct from the exhaustive winner."""

import json
import unittest
from .boundary import boundary
from .depth import SEEDS
from .final import Sample
from .mixed import ROOT
from .test_factors import load


class BoundaryTest(unittest.TestCase):
    def test_paired_fury_cutoff(self):
        data, report = load("fury")
        rows = data["rows"]
        paired = json.loads((ROOT / "boundary_fury.json").read_bytes())
        self.assertEqual(paired["design"], report["design"])
        keys = boundary(rows, report["scores"])
        self.assertEqual(keys, [10, 46])
        cheap, winner = keys
        self.assertEqual(report["final"]["shortlist"][-1], cheap)
        self.assertNotIn(winner, report["final"]["shortlist"])
        self.assertEqual(
            max(range(len(rows)), key=lambda i: rows[i]["reference"]["dps"]), winner
        )
        self.assertEqual(rows[winner]["cost"] - rows[cheap]["cost"], 5000)
        self.assertNotEqual(rows[winner]["gear"], rows[cheap]["gear"])
        samples = paired["samples"]
        self.assertEqual(len(samples), 4)
        for j in range(2):
            a, b = samples[2 * j : 2 * j + 2]
            self.assertEqual([a["i"], b["i"]], keys)
            self.assertEqual(a["seed"], SEEDS["fury"] + 7000000 + j)
            self.assertEqual(a["n"], 2000)
            Sample.from_simc(a["n"], a["dps"], a["se"])
            self.assertEqual(dict(a, i=winner), b)
