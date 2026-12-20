import unittest
from forever_response import design, predict, Corners, Curve, CASES


class ResponseTest(unittest.TestCase):
    def test_stratified_control(self):
        for axes in CASES.values():
            points = list(design(axes))
            other = list(design(axes,True))
            self.assertEqual(len(set(tuple(d.values()) for d,p in points+other)),72)
            self.assertEqual([p for d,p in points],[p for d,p in other])
            self.assertEqual(len(set(tuple(d.values()) for d,p in points)), 36)
            self.assertTrue(all(p > 0 and all(a < d[i] < b for i,a,b in axes) for d,p in points))
            self.assertEqual(len(set(p for d,p in points)),36)

    def test_plateau_removes_cross_term_growth(self):
        curve = Curve(17, ((0,0),(50,20),(100,20)), ("rising","plateau"),(0,0,0))
        model = Corners(((17,0,100),(18,0,10)),(100,110,120,140),(curve,))
        self.assertNotEqual(model.interpolate({17:50,18:10}), model.interpolate({17:100,18:10}))
        for x in (0,15,50,100):
            for method in ("warped","additive"):
                self.assertAlmostEqual(predict(model,{17:x},method),curve.at(x))
        self.assertAlmostEqual(predict(model,{17:50,18:10},"warped"),40)
        self.assertAlmostEqual(predict(model,{17:100,18:10},"warped"),40)
        self.assertAlmostEqual(predict(model,{17:100,18:10},"additive"),30)
        self.assertIsNone(predict(model,{17:101},"warped"))

    def test_cross_zero_preserves_local_effect_and_sign(self):
        c = Curve(17,((-5,-10),(0,0),(5,0)),("rising","plateau"),(0,0,0))
        m = Corners(((17,-5,5),(18,-1,1)),(0,2,10,20),(c,))
        for v in [-1,0,1]:
            self.assertAlmostEqual(predict(m,{17:5,18:v},"warped"),predict(m,{18:v},"warped"))
            self.assertAlmostEqual(predict(m,{17:-5,18:v},"warped"),
                                   m.interpolate({17:-5,18:v})-m.interpolate({}))
