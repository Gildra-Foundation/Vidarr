"""Differential checks for paired calibration on fresh samples and cache reads."""
from unittest import TestCase,skipUnless
from unittest.mock import patch
import gear_core
import market_search
import stat_corners
from test_stat_curves import Samples,profile


@skipUnless(gear_core.library(),"Build libgear.so")
class Calibration(TestCase):
    def test_slope_samples_cache_and_rank_error(self):
        for noise in (False, True):
            def probe():
                engine=Samples(lambda hit,s,a: 1.2*min(hit,7)+s*7-a*.011,None,noise)
                return market_search.slopes(engine,profile())
            with patch.object(gear_core,'library',return_value=None):
                weights,rows=probe()
                errors=stat_corners.weight_errors(rows)
            with patch('statistics.stdev',side_effect=AssertionError("Python variance")):
                self.assertEqual((weights,rows),probe())
                self.assertEqual((weights,errors),gear_core.read_weights(rows,market_search.FIELDS,market_search.WEIGHT_STEPS))

    def test_each_weapon_hand_uses_its_own_slope(self):
        class Weapon:
            def score(self,request):
                p=request["raid"]["parties"][0]["players"][0]
                x=p.get("bonusStats",{}).get("pseudoStats",[0]*3)
                return [1.71*x[0] + x[1]*(j%3) - .31*x[2] for j in range(request["simOptions"]["iterations"])]
        def probe():
            return market_search.slopes(Weapon(),profile(),fields=market_search.WEAPON_FIELDS,add=market_search.weapon_perturb)
        with patch.object(gear_core,'library',return_value=None):
            expected=probe()
        with patch('statistics.stdev',side_effect=AssertionError("Python variance")):
            self.assertEqual(expected,probe())
