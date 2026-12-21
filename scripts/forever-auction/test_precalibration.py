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

    def test_weapon_and_stat_controls_share_only_equal_seeded_baselines(self):
        from market_search import probe_engine, WEAPON_FIELDS, weapon_perturb, slopes
        _,player=combat_player(self.p,self.catalog,None,750,3241701)
        engine=Counter()
        bases={}
        a=probe_engine(engine,None,"stats",FIELDS,bases=bases)
        slopes(a,player.request)
        b=probe_engine(engine,None,"hands",WEAPON_FIELDS,bases=bases)
        actual=slopes(b,player.request,fields=WEAPON_FIELDS,add=weapon_perturb)
        expected=slopes(Counter(),player.request,fields=WEAPON_FIELDS,add=weapon_perturb)
        self.assertEqual(actual,expected)
        self.assertEqual((b.executed,b.reused),(576,96))
        other=copy.deepcopy(player.request)
        other["encounter"]["duration"]+=1
        c=probe_engine(engine,None,"different",WEAPON_FIELDS,bases=bases)
        slopes(c,other,fields=WEAPON_FIELDS,add=weapon_perturb)
        self.assertEqual((c.executed,c.reused),(672,0))

    def test_prepared_matches_cold_and_scope(self):
        cold = self.search(None)
        engine = Counter()
        self.assertEqual(8160,precalculate(engine,self.p,self.catalog,None,self.cache,True))
        self.assertEqual(engine.done,8160)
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
        from market_search import probe_engine
        probes = probe_engine(Broken(),self.cache,"incomplete",FIELDS,writing=True)
        with self.assertRaisesRegex(ValueError,"Incomplete paired probe"):
            probes.score({})
        self.assertEqual(self.cache.get_fights(probes.keys),{})
        with self.assertRaisesRegex(ValueError,"Incomplete paired probe"):
            precalculate(Broken(),self.p,self.catalog,None,self.cache,True)
        self.assertEqual(7584,precalculate(Counter(),self.p,self.catalog,None,self.cache,False))


class Idle(unittest.TestCase):
    def setUp(self):
        state = TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.jobs = Jobs(state.name,"revision")
        self.jobs.initialize()
        self.idle = self.jobs.calibration
        self.body = dict(source="market",budget=50,slots=[1,3,7],profile={"id":1},primary=None)

    def test_loss_of_interest_and_deduplication(self):
        self.assertTrue(self.idle.request("alice","a",self.body))
        lease = self.idle.take()
        self.assertFalse(self.idle.request("eve","a",self.body))
        self.assertTrue(self.idle.request("alice","b",self.body))
        self.idle.cancel("alice","a")
        self.idle.cancel("eve","b")
        self.assertTrue(self.idle.allowed(lease))
        self.idle.cancel("alice","b")
        self.assertFalse(self.idle.allowed(lease))
        self.assertFalse(self.idle.request("eve","new",self.body))
        self.assertIsNone(self.jobs.latest("alice"))

    def test_bounds_and_drain(self):
        for overrides in (dict(source="loot"),dict(slots=[1]),dict(budget=0),dict(owned=[{}])):
            self.assertFalse(self.idle.request("a","t",dict(self.body,**overrides)))
        with self.assertRaises(ValueError):
            self.idle.request("a","t",dict(self.body,profile={"id":float("nan")}))
        self.assertTrue(self.idle.request("a","t",self.body))
        lease = self.idle.take()
        lease["until"] = 0
        self.assertFalse(self.idle.allowed(lease))
        self.assertTrue(self.jobs.idle())
        with self.jobs.connect() as db:
            db.execute("INSERT INTO drain VALUES ('revision')")
        self.assertFalse(self.jobs.idle())

    def test_preempt_real_process_and_prioritize_active_job(self):
        import subprocess
        import sys
        from threading import Timer
        from market_jobs import warm_standby
        self.assertTrue(self.idle.request("alice","a",self.body))
        with subprocess.Popen([sys.executable,"-c","import time;time.sleep(10)"],
                              stdin=subprocess.PIPE,start_new_session=True) as proc:
            submit = Timer(.06,lambda:self.jobs.add("bob",dict(source="market",slots=[1])))
            submit.start()
            try:
                warm_standby(self.jobs,proc,self.idle.take())
            finally:
                submit.join()
            self.assertEqual(proc.returncode,-9)
        self.assertIsNone(self.idle.take())
        self.assertIsNotNone(self.jobs.take())
        self.assertFalse(self.jobs.idle())
