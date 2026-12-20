from unittest import TestCase

from forecast_metrics import evaluate, passes


class MetricsTest(TestCase):
    def test_equal_observations_and_unresolved_predicted_ties(self):
        r = evaluate([5, 5, 8], [5, 4, 5], [6, 5, 12])
        self.assertEqual(r["comparable"], 2)
        self.assertEqual(r["inversions"], 0)
        self.assertEqual(r["ties"], 1)
        self.assertEqual(r["ranking_error"], .25)
        self.assertEqual(r["median_absolute_error"], 1)
        self.assertEqual(r["misses"], ["dps", "value"])

    def test_multiple_truth_winners_and_no_upgrade(self):
        self.assertFalse(evaluate([2, 4, 4], [1, 5, 4], [3, 1, 1])["misses"])
        self.assertEqual(evaluate([0, -5], [3, -5], [2, 1])["misses"], ["dps", "value"])
        self.assertFalse(evaluate([-2, -3], [-3, -2], [1, 1])["misses"])

    def test_both_metrics_and_per_profile_winners_are_guarded(self):
        def row(a,b,*misses):
            return dict(median_absolute_error=a,ranking_error=b,misses=misses)
        for a,b,want in [(9,.2,True),(9.1,.2,False),(8,.201,False),(10,.18,True),(11,.1,False)]:
            old = {"fury":row(10,.2)}
            trial = {"fury":row(a,b)}
            self.assertEqual(passes(old,trial),want)
            self.assertFalse(passes(old,{"fury":row(a,b,"value")}))
        self.assertFalse(passes({"a":row(10,.2,"dps"),"b":row(10,.2)},
                                {"a":row(5,.1),"b":row(5,.1,"dps")}))
        self.assertFalse(passes({"a":row(0,0)},{"a":row(0,0)}))

    def test_reject_incomplete_or_invalid_design(self):
        for predictions, prices in [([1], [1,2]), ([1,2],[0,2]), ([1,float("nan")],[1,2])]:
            with self.assertRaises(ValueError):
                evaluate([1,2],predictions,prices)
