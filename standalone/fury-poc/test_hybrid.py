from unittest import TestCase
from unittest.mock import patch
from hybrid import search, top
from hybrid_report import audit


class HybridTest(TestCase):
    def test_ties_have_stable_order(self):
        rows = {k: dict(dps=10) for k in "gfedcba"}
        self.assertEqual(top(rows), list("abcde"))

    def test_final_winner_can_change(self):
        candidates = [(i, str(i), "profile") for i in range(117)]

        def screen(c, **kwargs):
            i, k, _ = c
            return k, dict(dps=i + 1, se=1, n=400, seed=6200000 + i)

        def final(c, **kwargs):
            self.assertTrue(kwargs["final"])
            i, k, _ = c
            return k, dict(dps=200 - i, se=1, n=2500, seed=6400000 + i)

        with patch("hybrid.load", return_value={}), patch(
            "hybrid.rust_score", side_effect=screen
        ), patch("hybrid.sim_score", side_effect=final) as sim:
            run = search(candidates, "simc", "rust")
        self.assertEqual(sim.call_count, 5)
        self.assertEqual(run["shortlist"], ["116", "115", "114", "113", "112"])
        self.assertEqual(run["winner"], "112")
        indices = {k: i for i, k, _ in candidates}
        audit(run, indices, 6200000)
        run["final"].pop("114")
        with self.assertRaisesRegex(ValueError, "finalists"):
            audit(run, indices, 6200000)
