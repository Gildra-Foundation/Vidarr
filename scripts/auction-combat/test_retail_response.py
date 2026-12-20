from unittest import TestCase

from retail_response import design, probes, effective, response, SPECS


class RetailTest(TestCase):
    def test_grid(self):
        for spec in SPECS:
            points = list(design())
            self.assertEqual(len(set(d for d,_ in points)),36)
            self.assertEqual(len(set(p for _,p in points)),36)
            self.assertTrue(all(p > 0 for _,p in points))
            self.assertEqual(len(set(probes())),16)
            self.assertFalse(set(probes()).intersection(d for d,_ in points))
            self.assertLess(min(d[2] for d,_ in points),-260)
            self.assertGreater(max(d[2] for d,_ in points),260)

    def test_second_grid_is_disjoint_and_keeps_costs(self):
        first, second = list(design()), list(design(mirrored=True))
        self.assertEqual([p for _,p in first],[p for _,p in second])
        controls = {d for d,_ in second}
        self.assertEqual(len(controls),36)
        self.assertFalse(controls.intersection(set(probes()) | {d for d,_ in first}))

    def test_diminishing_return(self):
        self.assertAlmostEqual(effective(1320,44),1320)
        self.assertAlmostEqual(effective(1760,44),1716)
        self.assertAlmostEqual(effective(2640,44),2376)
        self.assertAlmostEqual(effective(-1,44),0)
        self.assertAlmostEqual(effective(4400,44),3344)

    def test_gain_uses_directional_probes(self):
        # A 150-point rise at the first haste knee is worth 135 raw
        # effective points. The same size decrease is worth 150.
        origin = [1000,1000,1320,1100,410]
        slopes = [1,1,1,1,1,.9,1,1,1,1]
        for x,want in [(0,0),(-150,-150),(150,135),(300,270),(-300,-300)]:
            d = [0,0,x,0,0]
            self.assertAlmostEqual(response(origin,d,slopes,[0]*6,"curve"),want)

    def test_signed_interaction_is_bounded_by_measured_pair(self):
        for x,y,want in [(75,75,5),(75,-75,-5),(-150,-150,20),(300,150,20)]:
            d = [0,x,y,0,0]
            self.assertAlmostEqual(response([700]*5,d,[0]*10,[20,0,0,0,0,0],"signed"),want)

    def test_dbc_knees_are_crossed_on_each_profile(self):
        for haste in (1167,1577,1282):
            totals = [haste+d[2] for d,_ in design()]
            self.assertLess(min(totals), 1320)
            self.assertGreater(max(totals), 1320)
