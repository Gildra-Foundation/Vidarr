"""Preserve repeated group probes and the order seen by the combat worker."""
from itertools import zip_longest
from unittest import TestCase,skipUnless
from test_gear_core import market
from stat_corners import Corners,interactions
from stat_curves import RATINGS
from market_search import quick_baskets, basket_estimator, item_score
from combat_batches import canonical
import swap_calibration
import gear_core


@skipUnless(gear_core.library(),"Build libgear.so")
class Swaps(TestCase):
    def test_paired_groups_sets_and_efficiency_order(self):
        for seed in range(7):
            player,book,opts=market(seed,70,seed%2==1)
            model=Corners(((0,0,100),(1,0,150)),(100.,180.,270.,380.))
            weights={0:1.55,1:2.33}
            hands={14:2.,15:.33}
            limit=24
            baseline=[100.]*32
            fitted=model.adjusted(weights)
            fitted_beam=quick_baskets(player,book,opts,fitted,70,limit,hands,model)
            raw=quick_baskets(player,book,opts,weights,70,limit,hands)
            pool=list(dict.fromkeys(x for both in zip_longest(fitted_beam,raw) for x in both if x is not None))
            self.assertGreater(len(pool),limit)
            estimate=basket_estimator(player,item_score(player,fitted,hands),interactions(player,model,fitted))
            probes=[]
            def measure(gears,n):
                probes.extend(gears)
                return [[103.+3*i]*n for i,_ in enumerate(gears)]
            offsets=swap_calibration.calibrate(player,book,70,pool,estimate,measure,baseline,limit//3)
            expected=swap_calibration.prioritize(player,book,70,pool,lambda g:estimate(g)+offsets(g),limit)
            with gear_core.prepare(player,book,list(opts),70) as job:
                job.fit(model,(),weights,{},hands,limit,RATINGS)
                actual,jobs=job.preview(job.options,True)
                self.assertEqual(pool,actual)
                self.assertEqual(probes,jobs)
                self.assertEqual(expected,job.refine(actual,jobs,baseline,[[103.+3*i]*32 for i,_ in enumerate(jobs)]))
                self.assertEqual([canonical(g,player.catalog) for g in pool],job.canonical(pool))
