import copy
from tempfile import TemporaryDirectory
import unittest

from market_jobs import Jobs, WeightCache
from market_search import precalculate, run, calibration_key, combat_player, FIELDS
from test_market_search import Fights
import test_market_search


class Counter(Fights):
    def __init__(self,fail_after=None):
        self.done = 0
        self.fail_after = fail_after

    def score(self,request):
        if self.fail_after is not None and self.done>=self.fail_after:
            raise InterruptedError()
        self.done += request["simOptions"]["iterations"]
        return super().score(request)


class Calibration(unittest.TestCase):
    def setUp(self):
        fixture = test_market_search.Picker()
        fixture.setUp()
        self.p,self.catalog,self.book = fixture.p,fixture.catalog,fixture.book
        state = TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.jobs = Jobs(state.name)
        self.jobs.initialize()
        self.cache = WeightCache(self.jobs,"alice","release")

    def search(self,cache):
        return run(Counter(),self.p,self.catalog,self.book,1,40000,[10,11],"full",150,weight_cache=cache)

    def test_partial_never_ranked_and_replays_completed_windows(self):
        reference = self.search(None)
        engine = Counter(13*48)
        with self.assertRaises(InterruptedError):
            precalculate(engine,self.p,self.catalog,None,self.cache,False)
        self.assertIsNone(self.cache.get_weights(reference["weightProfile"]))
        result = self.search(self.cache)
        self.assertEqual(engine.done,result["weightFightsReplayed"])
        self.assertEqual(7584,result["weightFights"]+engine.done)
        for k in ("bestDps","bestValue","weights","baselineDps","weightProfile"):
            self.assertEqual(reference[k],result[k])

    def test_prepared_matches_cold_and_scope(self):
        cold = self.search(None)
        self.assertEqual(8256,precalculate(Counter(),self.p,self.catalog,None,self.cache,True))
        self.assertEqual(0,precalculate(Counter(0),self.p,self.catalog,None,self.cache,True))
        warm = self.search(self.cache)
        self.assertEqual(warm["weightFights"],0)
        self.assertTrue(warm["weightsReused"])
        for k in ("weights","bestDps","bestValue","scored","simulationFights"):
            self.assertEqual(cold[k],warm[k])
        for owner,release in (("bob","release"),("alice","other")):
            with self.assertRaises(InterruptedError):
                precalculate(Counter(0),self.p,self.catalog,None,WeightCache(self.jobs,owner,release),True)
        changed = copy.deepcopy(self.p)
        changed["raid"]["parties"][0]["players"][0]["equipment"]["items"][10] = {"id":2}
        with self.assertRaises(InterruptedError):
            precalculate(Counter(0),changed,self.catalog,None,self.cache,False)
        with self.assertRaises(InterruptedError):
            precalculate(Counter(0),self.p,self.catalog,dict(scenario="aoe",fightLengthSeconds=100,targets=2),self.cache,False)

    def test_identity_follows_actual_probes(self):
        _,player = combat_player(self.p,self.catalog,None,750,11)
        key = calibration_key(player,FIELDS)
        player.request["simOptions"].update(iterations=100,randomSeed="414")
        self.assertEqual(key,calibration_key(player,FIELDS))
        self.assertNotEqual(key,calibration_key(player,FIELDS[:-1]))
        player.request["simOptions"].update(useLabeledRands=False)
        self.assertNotEqual(key,calibration_key(player,FIELDS))

    def test_bad_output_not_saved(self):
        class Broken(Counter):
            def score(self,request):
                return [float("nan")]*48
        with self.assertRaisesRegex(ValueError,"Incomplete paired probe"):
            precalculate(Broken(),self.p,self.catalog,None,self.cache,True)
        self.assertEqual(7584,precalculate(Counter(),self.p,self.catalog,None,self.cache,False))
