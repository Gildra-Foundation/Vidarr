import json
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retail_search.roster import classify, search_profile, BINARY
from retail_search.search import Unsupported


class Registry(unittest.TestCase):
    def test_all_routes(self):
        manifest = json.loads(Path("data/manifest.json").read_text())
        hunter = Path("tests/marks_mid2_stock.simc").read_text()
        for code in manifest["specs"]:
            self.assertEqual(
                classify(int(code), hunter), "sentinel" if code == "254" else "external"
            )
        for name, expected in [("MID1", "slayer"), ("MID2", "slayer_mid2")]:
            self.assertEqual(
                classify(72, Path("../fury-poc/inputs", name + ".simc").read_text()),
                expected,
            )
        self.assertEqual(
            subprocess.check_output([BINARY], text=True), Path("ROSTER.md").read_text()
        )

    def test_entire_search_falls_back(self):
        hunter = Path("tests/marks_mid2_stock.simc").read_text()

        def unsupported(profile, keys):
            raise Unsupported()

        def forbidden(*args):
            self.fail("An unrelated model was invoked")

        for spec, adapters in [
            (63, {"sentinel": forbidden, "external": forbidden}),
            (254, {}),
            (254, {"sentinel": unsupported}),
        ]:
            run = search_profile(
                spec,
                hunter,
                range(8),
                adapters,
                lambda k, n, s: dict(dps=100 + k, se=1, n=n, seed=s),
                seed=100,
                budgets=(100,),
                reference_n=20,
                workers=2,
            )
            self.assertEqual(run["method"], "reference")
            self.assertEqual(len(run["scores"]), 8)
            self.assertEqual(len(run["final"]["rounds"][0]["batches"]), 5)

    def test_supported_builder_scores_once_and_verifies_five(self):
        import marks_consumable_grid as g

        profile = g.c.PROFILE.read_text()
        cache = g.m.load()
        calls = []

        def score(text, keys):
            self.assertEqual(profile, text)
            calls.append(keys)
            return g.score(cache, keys, 12, 1200)

        run = search_profile(
            254,
            profile,
            range(8),
            {"sentinel": score},
            lambda k, n, s: dict(dps=100 + k, se=1, n=n, seed=s),
            seed=100,
            budgets=(100,),
            reference_n=20,
            workers=2,
        )
        self.assertEqual(calls, [list(range(8))])
        self.assertEqual(run["method"], "model")
        self.assertEqual(len(run["final"]["rounds"][0]["batches"]), 5)
