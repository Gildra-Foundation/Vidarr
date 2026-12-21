"""DEV must stop on a missing kernel and never enter reference search paths."""
from contextlib import ExitStack
from os import environ
from unittest import TestCase,skipUnless
from unittest.mock import patch

import gear_core
import market_search
from improvements import market_book,Improvements
from player_gear import PlayerGear


class WorkerTests(TestCase):
    def test_service_requires_native_kernel(self):
        with patch.dict(environ,GILDRA_GEAR_LIBRARY=""):
            with self.assertRaises(RuntimeError):
                gear_core.require_library()
            with self.assertRaises(RuntimeError):
                gear_core.library()

    @skipUnless(gear_core.library(),"Build libgear.so")
    def test_both_modes_and_upgrade_replay_stay_native(self):
        from test_retail_features import Combat,Parity
        case=Parity()
        case.setUp()
        case.items[4]={"id":1}
        case.catalog.items[1]["type"]=5
        case.catalog.items[2]["type"]=7
        case.catalog.enchants[8491]=[dict(name="Forceful",effectId=8491,type=5,extraTypes=[7])]
        snap=dict(auctions=[dict(id=100,item={"id":2},quantity=1,buyout=100)],
                  commodities=[dict(id=101,item={"id":252488},unit_price=15,quantity=2)])
        with ExitStack() as stack:
            stack.enter_context(patch.dict(environ))
            gear_core.require_library()
            for module,names in ((market_search,"domains survivors quick_baskets free_finalists item_score"),
                    (PlayerGear,"valid receipt eligible_slots ranking_stats"),(Improvements,"choices payment expand"),
                    (market_search.stat_corners,"designs boundary_swaps all_ranges screen weight_errors interactions"),
                    (market_search.stat_curves,"_measure _refine"),(market_search.swap_calibration,"refine")):
                for name in names.split():
                    stack.enter_context(patch.object(module,name,side_effect=AssertionError(name)))
            for mode,enhanced in (("quick",False),("full",False),("full",True)):
                book=market_book(snap,case.catalog,enhanced)
                def run(**kwargs):
                    return market_search.run(Combat(),case.p,case.catalog,book,1,130,[4,6],mode,**kwargs)
                answer=run()
                self.assertEqual(answer["bestDps"]["gain"],22 if enhanced else 8)
                replay=run(resume=answer)
                for key in ("bestDps","bestValue","cursor","visited"):
                    self.assertEqual(answer[key],replay[key])
