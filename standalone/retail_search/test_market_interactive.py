"""Audit captured interactive SimC streams against independent full runs."""

import json
import unittest

from .final import Sample
from .market_reference import ROOT, load_case


class InteractiveMarketTest(unittest.TestCase):
    def test_live_screen(self):
        for name, base in (("frost", 530000000), ("fury", 540000000)):
            with self.subTest(name=name):
                source, digest = load_case(name)
                record = json.loads(
                    (ROOT / f"ring_{name}_interactive.json").read_bytes()
                )
                reference = json.loads(
                    (ROOT / f"ring_{name}_reference.json").read_bytes()
                )
                self.assertEqual(record["source_sha256"], digest)
                self.assertEqual(reference["source_sha256"], digest)
                self.assertEqual(record["spec"], name)
                self.assertEqual(record["domain"], len(source["screen"]))
                self.assertNotIn("market_preview_timeout", record["reasons"])
                self.assertGreater(record["totalMs"], record["screenMs"])
                self.assertGreater(record["screenMs"], 0)
                stages = {}
                for n in (100, 750, 2000):
                    stage = {}
                    for row in record["runs"][str(n)]:
                        i = row["i"]
                        self.assertNotIn(i, stage)
                        self.assertEqual(row["seed"], base + n * 100 + i)
                        self.assertEqual(row["n"], n)
                        stage[i] = Sample.from_simc(n, row["dps"], row["se"])
                    self.assertIn(0, stage)
                    stages[n] = stage
                self.assertEqual(set(stages[100]), set(range(record["domain"])))
                top = sorted(set(stages[100]) - {0}, key=lambda i: -stages[100][i].dps)[
                    :5
                ]
                self.assertTrue(set(top) <= stages[750].keys())
                self.assertTrue(stages[2000].keys() <= stages[750].keys())
                best = max(stages[100], key=lambda i: reference["scores"][i]["dps"])
                self.assertIn(best, stages[2000])
                self.assertEqual(record["purchases"], [best] if best else [])
                self.assertEqual(
                    best, max(stages[2000], key=lambda i: stages[2000][i].dps)
                )
