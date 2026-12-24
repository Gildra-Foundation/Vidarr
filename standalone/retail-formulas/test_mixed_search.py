from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import patch
import mixed_search as x


class Mixed(TestCase):
    def setUp(self):
        self.keys = [0, 1, 2, 3, 4]
        self.adapter = x.ByHaste(None, "lock", x.grid("lock"), {}, self.keys, 160)

    def test_seed_layout(self):
        seen = set()
        for build in x.BASES:
            rows = x.grid(build)
            self.assertEqual(len(set(map(tuple, rows))), 96)
            self.assertTrue(all(sum(row[1:]) == 2400 for row in rows))
            for method in ("reference", "model"):
                start = x.seed(build, method)
                seeds = range(start, start + len(rows) + 160 * 10)
                self.assertTrue(seen.isdisjoint(seeds))
                seen.update(seeds)
        jobs = list(self.adapter.plan(self.keys, 250, 10, 12))
        self.assertEqual([j["keys"] for j in jobs[:3]], [[0, 1], [2, 3], [4]])
        self.assertEqual([j["blocks"] for j in jobs], [8, 8, 8, 4, 4, 4])
        self.assertEqual(next(self.adapter.plan([1], 250, 22, 12))["seed"], 22)

    def test_divergence_discards_whole_group_only(self):
        calls = []

        def fake(job):
            s, n, k, b = job
            calls.append((s, k))
            base = s * 10000 + (k == 1 and s == 10)
            return {base + i: s + i for i in range(n * b)}

        with patch.object(self.adapter, "_run", fake), ThreadPoolExecutor(5) as pool:
            result = self.adapter.paired_batches(self.keys, 250, 10, 8, pool)
        self.assertEqual(len(result), 40)
        self.assertEqual(len(calls), 7)
        self.assertEqual(self.adapter.jobs[0]["retry"], [810, 970])
        self.assertNotIn("retry", self.adapter.jobs[1])
        for k, seed in enumerate([810, 970, 330, 330, 650]):
            self.assertAlmostEqual(
                sum(result[k, 10 + i]["dps"] for i in range(8)) / 8, seed + 999.5
            )
            self.assertIn((seed, k), calls)

    def test_bad_reports_do_not_fall_back(self):
        with patch.object(
            self.adapter, "_run", side_effect=ValueError("Invalid report")
        ), ThreadPoolExecutor(5) as pool:
            with self.assertRaisesRegex(ValueError, "Invalid report"):
                self.adapter.paired_batches(self.keys, 250, 10, 8, pool)


class BaselineSensitivity(TestCase):
    def test_reference_only_and_matching_inputs(self):
        import mixed_baseline as b

        meta = b.setup("aim_mid")
        model = dict(
            method="model",
            grid=x.grid("aim_mid"),
            scores={i: dict(dps=100) for i in range(96)},
        )
        reference = dict(
            method="reference",
            grid=x.grid("aim_mid"),
            scores={i: dict(dps=100) for i in range(96)},
        )
        row = dict(meta=meta, sample=dict(dps=125, se=1, n=b.N, seed=meta["seed"]))
        _, _, _, before, after = b.compare(row, model, reference)
        self.assertEqual(before, 0)
        self.assertAlmostEqual(after, 20)
        self.assertEqual(reference["scores"][0]["dps"], 100)
        self.assertEqual(
            [n for n, _ in b.contrasts(model, reference).values()], [96, 144, 144, 48]
        )
        with self.assertRaises(ValueError):
            b.compare(row, reference, model)
        with self.assertRaises(ValueError):
            b.compare(row, model, dict(reference, grid=x.grid("aim3")))
        row["sample"]["seed"] += 1
        with self.assertRaises(ValueError):
            b.compare(row, model, reference)


class WorkerParity(TestCase):
    def test_numeric_keys_and_timing_are_normalized(self):
        import json
        from paired_workers import signature

        actual = dict(
            final=dict(seconds=1, scores={2: 15, 11: 14}), processes=[{"seed": 11}]
        )
        stored = json.loads(json.dumps(actual))
        stored["final"]["seconds"] = 2
        self.assertEqual(signature(stored), signature(actual))
        stored["final"]["scores"]["2"] += 1
        self.assertNotEqual(signature(stored), signature(actual))
        stored["final"]["scores"]["2"] -= 1
        stored["processes"][0]["seed"] += 1
        self.assertNotEqual(signature(stored), signature(actual))


class CritGroups(TestCase):
    def test_same_crit_and_haste_across_dropout(self):
        from paired_iterations import ByHasteCrit

        keys = [26, 18, 19, 27, 24]
        adapter = ByHasteCrit(None, "stargazer", x.grid("stargazer"), {}, keys, 160)
        jobs = list(adapter.plan(keys, 250, 10, 8))
        self.assertEqual([j["keys"] for j in jobs], [[26, 27], [18, 19], [24]])
        self.assertEqual([j["seed"] for j in jobs], [10, 170, 650])
        jobs = list(adapter.plan([19, 27], 250, 18, 8))
        self.assertEqual([j["seed"] for j in jobs], [178, 18])
        self.assertEqual([adapter.backup(j) for j in jobs], [[1138], [1298]])

    def test_compare_replays_both_policies_from_same_screen(self):
        import crit_groups as c

        screen = dict(grid=x.grid("stargazer"))

        def replay(data, build, first, path, *args):
            self.assertIs(data, screen)
            self.assertEqual(first, x.seed("stargazer", "model") + 96)
            return dict(
                **data,
                final=dict(remaining=[26], fights=2000, seconds=1),
                discarded=0,
                total_seconds=2
            )

        with patch.object(x, "load_screen", return_value=screen), patch.object(
            x, "check_final", side_effect=replay
        ) as verify, patch("builtins.print"):
            c.compare("stargazer", "model", None)
        self.assertEqual(verify.call_count, 2)
        original, alternative = verify.call_args_list
        self.assertNotEqual(original.args[3], alternative.args[3])
        self.assertIs(alternative.args[-1], c.ByHasteCrit)
