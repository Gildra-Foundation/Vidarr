"""Public controls only. GILDRA_ROTATION_* opt into paired real-binary checks."""
import json
import os
from pathlib import Path
import re
from statistics import mean, stdev
import subprocess
import time
import unittest

from combat_policy import FURY, CONTROLS, bind_trinkets, compile_policy
from market_jobs import demos, import_request, validate
from precalibration import weight_key
from variants import MarketCatalog


def policy(*keys, mode="priority", **options):
    return dict(dict(version=1, edition="forever", spec="warrior-fury", mode=mode,
                     rules=[dict(ability=a, conditions=[]) for a in keys],
                     trinkets=False, consumables=False, buffs=[]), **options)


def profile():
    return import_request(demos()["warrior-fury"])


def fingerprint(config):
    req = profile()
    req["simOptions"] = {}
    compile_policy(req, config)
    return weight_key(req, "test", [], [], [], 100)


class PolicyTest(unittest.TestCase):
    def test_bad_inputs(self):
        for config in [None, {}, policy(), policy("bloodrage", "bloodrage"),
                       policy("execute", version=True), policy("rampage"), policy("execute", edition="retail"),
                       policy("bloodrage", trinkets=1), policy("execute", buffs=["windfuryTotem"] * 2),
                       policy("execute", mode="sequence"), policy("execute", actions="foo")]:
            with self.subTest(config=config), self.assertRaises(ValueError):
                compile_policy(profile(), config)
        req = profile()
        req["raid"]["parties"][0]["players"][0]["talentsString"] = "30303213002-05053004512210023"
        with self.assertRaises(ValueError):
            compile_policy(req, policy("bloodthirst"))
        with self.assertRaises(ValueError):
            compile_policy(import_request(demos()["mage-fire"]), policy("bloodrage"))

    def test_conditions(self):
        for condition in [dict(kind="rage", op="gte", value=True), dict(kind="seconds", op="gte", value=-1),
                          dict(kind="phase", value="any"), dict(kind="targets", op="lte", value=9),
                          dict(kind="buff", aura="untrusted", active=True), dict(kind="stacks", op="gte", value=4)]:
            p = policy("execute")
            p["rules"][0]["conditions"].append(condition)
            with self.subTest(condition=condition), self.assertRaises(ValueError):
                compile_policy(profile(), p)

    def test_calibration_identity(self):
        a, b = "whirlwind", "bloodthirst"
        self.assertEqual(fingerprint(policy(a, b, mode="set")), fingerprint(policy(b, a, mode="set")))
        base = fingerprint(policy(a, b))
        for mutation in [policy(b, a), policy(a), policy(a, b, trinkets=True),
                         policy(a, b, buffs=["leaderOfThePack"]), policy(a, b, consumables=True)]:
            self.assertNotEqual(base, fingerprint(mutation))


@unittest.skipUnless(os.getenv("GILDRA_ROTATION_SCORE"), "real WoWSims binaries not specified")
class ActualCombat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = MarketCatalog.load(Path(os.environ["GILDRA_ROTATION_DB"]))

    def measure(self, name, config=None, seconds=120, targets=1):
        spec = config["spec"] if config else "warrior-fury"
        body = dict(demo=spec, house=111, mode="quick", budgetGold=10000)
        if config is not None:
            body["combatPolicy"] = config
        req = validate(body, self.catalog, {111: {"faction": 3}})["profile"]
        if config is None:
            self.assertEqual(req, profile())
        req["encounter"].update(duration=seconds, targets=req["encounter"]["targets"][:1] * targets)
        req["simOptions"] = dict(iterations=100, randomSeed="3241701", useLabeledRands=True)

        def run(binary):
            return json.loads(subprocess.check_output([os.environ["GILDRA_ROTATION_"+binary]],
                input=json.dumps(req).encode()+b"\n", timeout=30))

        start = time.monotonic()
        scores = run("SCORE")["scores"]
        elapsed = time.monotonic() - start
        req["simOptions"]["debugFirstIteration"] = True
        result = run("CASTS")
        self.assertEqual(result["scores"], scores)
        self.assertEqual(len(scores), 100)
        casts = {k.split()[0]: v for k, v in result["casts"].items()}
        if spec == "warrior-fury":
            self.assertTrue(any("OtherActionAttack" in k for k in casts))
        print(name, round(mean(scores), 3), round(stdev(scores)/10, 3), round(elapsed, 3), casts)
        return scores, casts, result["logs"]

    def test_replaced_trinket(self):
        req = profile()
        compile_policy(req, policy("bloodthirst", trinkets=True))
        actor = req["raid"]["parties"][0]["players"][0]
        actor["equipment"]["items"][13] = {"id": 22954}
        bind_trinkets(actor)
        req["simOptions"] = dict(iterations=10, randomSeed="3241701", useLabeledRands=True)
        result = json.loads(subprocess.check_output([os.environ["GILDRA_ROTATION_CASTS"]],
            input=json.dumps(req).encode()+b"\n", timeout=30))
        casts = {k.split()[0]: v for k,v in result["casts"].items()}
        self.assertNotIn("item_id:13965",casts)
        self.assertGreater(casts["item_id:22954"],0)
        self.assertNotIn("spell_id:12328",casts)

    def test_control_builds(self):
        for spec, (_, _, spells) in CONTROLS.items():
            with self.subTest(spec=spec):
                _, casts, _ = self.measure(spec, policy(*spells, spec=spec, mode="set"), 60, 3)
                _, single, _ = self.measure(spec+"-priority", policy(*reversed(spells), spec=spec), 60)
                used = set(casts) | set(single)
                # The passive Judgement wrapper records the active seal rank in the damage report.
                self.assertTrue(all(f"spell_id:{20968 if sid == 20271 else sid}" in used for sid in spells.values()), used)
                with self.assertRaises(ValueError):
                    compile_policy(profile(), policy(*spells, spec=spec))

    def test_priority(self):
        self.measure("standard")
        first, second = "bloodthirst", "whirlwind"
        a, b = [self.measure(x, policy(x, y)) for x, y in ((first, second), (second, first))]
        self.assertNotEqual(mean(a[0]), mean(b[0]))
        for (_, casts, logs), expected in zip((a, b), ("23894", "1680")):
            actions = re.findall(r"^\[([\d.]+)\].*?Casting \{SpellID: (23894|1680).*?APL:", logs, re.M)
            self.assertEqual(actions[0][1], expected)
            self.assertGreater(len(actions), 10)
            for spell, cooldown in (("23894", 6), ("1680", 8)):
                times = [float(t) for t, key in actions if key == spell]
                self.assertGreater(len(times), 1)
                self.assertTrue(all(y - x >= cooldown - 0.01 for x, y in zip(times, times[1:])), times)
            self.assertTrue(all(float(y[0])-float(x[0]) >= 1.49 for x, y in zip(actions, actions[1:])))
            self.assertNotIn("spell_id:11597", casts)
            self.assertNotIn("spell_id:2687", casts)
            self.assertNotIn("item_id:13965", casts)

    def test_set_and_conditions(self):
        _, casts, _ = self.measure("set", policy(*FURY, mode="set", trinkets=True))
        self.assertGreater(casts["item_id:13965"], 0)
        self.assertGreater(casts["spell_id:23894"], 0)
        p = policy("bloodthirst", "whirlwind")
        p["rules"][0]["conditions"] = [dict(kind="targets", op="gte", value=3),
            dict(kind="seconds", op="gte", value=10), dict(kind="rage", op="gte", value=30)]
        _, one, _ = self.measure("one", p, 30)
        _, three, logs = self.measure("three", p, 60, 3)
        self.assertNotIn("spell_id:23894", one)
        self.assertGreater(three["spell_id:23894"], 0)
        self.assertGreaterEqual(float(re.search(r"^\[([\d.]+)\].*Casting \{SpellID: 23894", logs, re.M)[1]), 10)

    def test_long_encounter(self):
        p = policy("bloodthirst", "whirlwind")
        p["rules"][0]["conditions"] = [dict(kind="seconds", op="gte", value=550)]
        _, casts, logs = self.measure("long", p, 600)
        self.assertGreater(casts["spell_id:23894"], 0)
        self.assertGreaterEqual(float(re.search(r"^\[([\d.]+)\].*Casting \{SpellID: 23894", logs, re.M)[1]), 550)

    def test_buff_stack_and_execute_gates(self):
        p = policy("death-wish", "bloodthirst", "whirlwind")
        p["rules"][1]["conditions"] = [dict(kind="buff", aura="death-wish", active=True),
                                        dict(kind="stacks", op="gte", value=1)]
        _, active, _ = self.measure("flurry-during-wish", p)
        self.assertGreater(active["spell_id:23894"], 0)
        p["rules"].pop(0)
        _, inactive, _ = self.measure("no-wish", p)
        self.assertNotIn("spell_id:23894", inactive)
        p["rules"][0]["conditions"] = [dict(kind="phase", value="execute")]
        _, execute, logs = self.measure("execute-only", p)
        self.assertGreater(execute["spell_id:23894"], 0)
        self.assertGreaterEqual(float(re.search(r"^\[([\d.]+)\].*Casting \{SpellID: 23894", logs, re.M)[1]), 96)

    def test_movement_limits(self):
        # APL movement is a player decision. It cannot force the cancellation
        # of an active hardcast, even when the time gate has opened.
        from combat_policy import compare

        def walk(distance, start, end):
            return {"action": {"move": {"rangeFromTarget": {"const": {"val": str(distance)}}},
                    "condition": {"and": {"vals": [
                        compare({"currentTime": {}}, "OpGe", str(start) + "s"),
                        compare({"currentTime": {}}, "OpLt", str(end) + "s")]}}}}

        for spec, button in (("mage-fire", "fireball"), ("warrior-fury", "bloodthirst")):
            req = import_request(demos()[spec])
            compile_policy(req, policy(button, spec=spec))
            req["encounter"]["duration"] = 30
            req["simOptions"] = dict(iterations=30, randomSeed="3241701",
                                     useLabeledRands=True, debugFirstIteration=True)

            def measure():
                return json.loads(subprocess.check_output([os.environ["GILDRA_ROTATION_CASTS"]],
                                  input=json.dumps(req).encode() + b"\n", timeout=15))

            baseline = measure()
            actor = req["raid"]["parties"][0]["players"][0]
            actor["rotation"]["priorityList"][:0] = [walk(45, 1, 9), walk(actor["distanceFromTarget"], 9, 22)]
            moved = measure()
            log = moved["logs"]
            print("walk", spec, mean(baseline["scores"]), mean(moved["scores"]))
            if spec == "mage-fire":
                self.assertNotIn("Walking from", log)
                self.assertIn("[3.00] [ (#1)] Casting {SpellID: 10151}", log)
                self.assertEqual(moved["scores"], baseline["scores"])
            else:
                self.assertIn("Walking from 5.00 to 45.00 yards", log)
                self.assertIn("Stopped walking at 5.00 yards", log)
                casts = re.findall(r"^\[([\d.]+)\].*Casting \{SpellID: 23894", log, re.M)
                self.assertAlmostEqual(float(casts[1]), 14.71, delta=0.02)
                self.assertLess(mean(moved["scores"]), mean(baseline["scores"]))

    def test_reaction(self):
        for value in (True, 0, 1501, "100"):
            with self.assertRaises(ValueError):
                compile_policy(profile(), policy("bloodrage", reactionMs=value))
        fast, slow = [policy("bloodthirst", "whirlwind", reactionMs=n) for n in (100, 1500)]
        self.assertNotEqual(fingerprint(fast), fingerprint(slow))
        a = self.measure("reaction-100", fast)
        b = self.measure("reaction-1500", slow)
        self.assertNotEqual(a[0], b[0])

    def test_crossed_loadouts(self):
        from market_jobs import score_rotation_pair, CombatPool, SLOTS
        a = dict(policy=None, primary=None, changes=[])
        b = dict(policy=policy("bloodthirst", "whirlwind", trinkets=True),
                 primary=None, changes=[dict(slot=SLOTS[13], item=dict(id=22954))])
        with CombatPool(Path(os.environ["GILDRA_ROTATION_SCORE"])) as engine:
            result = score_rotation_pair(engine, self.catalog, dict(profile=profile(), rotationPair=[a,b]), None)
        first, second = result["rows"]
        self.assertEqual(result["simulationFights"], 3000)
        self.assertNotEqual(first["delta"], second["delta"])
        for row in result["rows"]:
            self.assertGreater(row["se"], 0)
            self.assertAlmostEqual(row["dps"][1]-row["dps"][0], row["delta"])
        print("cross", result)

    def test_value_receipt_replay(self):
        import json
        from tempfile import TemporaryDirectory
        from auctions import Buyouts
        from market_jobs import CombatPool, Jobs, score_rotation_pair
        from market_search import run

        prices = {19406: 10000, 23041: 100000}
        book = Buyouts([dict(id=i, item=dict(id=i), quantity=1, buyout=price)
                        for i, price in prices.items()], self.catalog.resolve)
        primary = dict(scenario="single-target", fightLengthSeconds=60, targets=1)
        original = profile()
        original["raid"]["parties"][0]["players"][0]["equipment"]["items"][13] = {}
        config = policy("bloodthirst", "whirlwind", trinkets=True)
        request = import_request(original)
        compile_policy(request, config)
        with TemporaryDirectory() as path, CombatPool(Path(os.environ["GILDRA_ROTATION_SCORE"])) as engine:
            result = run(engine, request, self.catalog, book, 3, 100000, [13], "full",
                         750, direct_small=True, primary=primary)
            self.assertEqual(result["bestDps"]["purchases"][0]["id"], 23041)
            self.assertEqual(result["bestValue"]["purchases"][0]["id"], 19406)
            jobs = Jobs(path, "v1")
            jobs.initialize()
            body = dict(comparisonKey="Fury", profile=original, source="market")
            job = jobs.add("owner", body)
            self.assertEqual(jobs.take(), job)
            result.update(comparisonKey="Fury", revision="v1", primary=primary, combatPolicy=config)
            jobs.checkpoint(job, result)
            jobs.finish(job, "done")
            replay = jobs.compare_rotations("owner", body, [dict(id=job, goal="bestValue"), job])
            self.assertEqual(jobs.take(), replay)
            with jobs.connect() as db:
                payload = db.execute("SELECT input FROM jobs WHERE id=?", (replay,)).fetchone()[0]
            measured = score_rotation_pair(engine, self.catalog, json.loads(payload), None)
            first, second = measured["rows"]
            self.assertEqual(first, second)
            self.assertEqual(measured["simulationFights"], 1500)
            self.assertGreater(first["delta"], 1.96 * first["se"])
            print("value replay", first)

    def test_equal_cost_trinket_winner_changes(self):
        # Synthetic lots, real database and effects. These are not live tradability claims.
        from auctions import Buyouts
        from market_jobs import CombatPool, score_rotation_pair
        from market_search import run
        items = [19406, 23041]
        book = Buyouts([dict(id=i, item=dict(id=i), quantity=1, buyout=10000) for i in items],
                       self.catalog.resolve)
        primary = dict(scenario="single-target", fightLengthSeconds=60, targets=1)
        original = profile()
        original["raid"]["parties"][0]["players"][0]["equipment"]["items"][13] = {}
        pair = []
        with CombatPool(Path(os.environ["GILDRA_ROTATION_SCORE"])) as engine:
            for enabled, expected in zip((False, True), items, strict=True):
                config = policy("bloodthirst", "whirlwind", trinkets=enabled)
                request = import_request(original)
                compile_policy(request, config)
                quick, full = [run(engine, request, self.catalog, book, 3, 10000, [13], mode,
                                   750, direct_small=True, primary=primary) for mode in ("quick", "full")]
                self.assertTrue(full["domainExhausted"])
                self.assertEqual(full["visited"], int(full["domainSize"]))
                for key in ("bestDps", "bestValue"):
                    self.assertEqual(quick[key], full[key])
                    self.assertEqual(full[key]["purchases"][0]["id"], expected)
                    self.assertEqual(full[key]["copper"], 10000)
                print("equal cost", enabled, expected, full["baselineDps"], full["bestDps"]["dps"])
                pair.append(dict(policy=config, primary=primary, changes=full["bestDps"]["changes"]))
            replay = score_rotation_pair(engine, self.catalog, dict(profile=original, rotationPair=pair), None)
            print("equal cost replay", replay)
            first, second = replay["rows"]
            self.assertLess(first["delta"], -1.96 * first["se"])
            self.assertGreater(second["delta"], 1.96 * second["se"])

    def test_maximum_scenarios(self):
        for spec, spells in [("warrior-fury", FURY)]+[(s, c[2]) for s,c in CONTROLS.items()]:
            with self.subTest(spec=spec):
                scores, casts, _ = self.measure("max-"+spec, policy(*spells, spec=spec, mode="set",
                                                                   trinkets=True), 600, 8)
                self.assertGreater(mean(scores), 0)
                self.assertTrue(any(key.startswith("spell_id:") for key in casts))
