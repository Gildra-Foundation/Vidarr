import unittest
from unittest.mock import patch
import marks_search as m
from marks_batch import profile, SENTINEL


class MarksSearch(unittest.TestCase):
    def test_native_builds(self):
        for build in m.BUILDS:
            args = profile(build)
            self.assertFalse(any(x.startswith("actions") for x in args))
            self.assertTrue(
                any(x.split("/")[0] == "hero_talents=sentinel:1" for x in args)
            )
            self.assertEqual(
                any("critical_precision:1" in x for x in args),
                build
                not in (
                    "precise",
                    "aim_mid",
                    "aim_base",
                    *m.marks_batch.WITH_EXPLOSIVE,
                ),
            )
        with self.assertRaises(ValueError):
            profile("unknown")

    def test_disjoint_grids_and_seeds(self):
        seen = set()
        for build in [None, *m.BUILDS]:
            rows = m.grid(build)
            self.assertEqual(len(set(rows)), 192 if build else 96)
            self.assertTrue(all(sum(row[1:]) == 2400 for row in rows))
            if build:
                self.assertTrue(set(rows).isdisjoint(m.grid(None)))
            for mode in m.SEEDS:
                start = m.seed_for(mode, build)
                seeds = range(start, start + len(rows) + 5 * len(m.budgets(build)))
                self.assertTrue(seen.isdisjoint(seeds))
                seen.update(seeds)

    def test_only_static_inputs_reach_model(self):
        with patch.object(
            m.subprocess, "check_output", return_value="200\n100\n"
        ) as call:
            scores = m.predict([0, 1], "critical")
        self.assertEqual(call.call_args.args[0][1:], [SENTINEL["critical"]])
        self.assertEqual(
            call.call_args.kwargs["input"],
            "109 491 1120 630 460 190\n109 491 1120 630 190 460\n",
        )
        self.assertEqual([x["dps"] for x in scores], [200, 100])

    def test_channel_trials(self):
        with patch.object(
            m.subprocess, "check_output", return_value="9000 1.5 800\n"
        ) as call:
            (row,) = m.predict([0], "rapid")
        self.assertEqual(
            call.call_args.args[0][1:], [m.BUILDS["rapid"], "800", "80999999"]
        )
        self.assertEqual(row, dict(dps=9000, se=1.5, n=800, seed=80999999))
        with patch.object(m.subprocess, "check_output", return_value="9000 1.5 799\n"):
            with self.assertRaises(ValueError):
                m.predict([0], "rapid")

    def test_extended_final_keeps_earlier_fights(self):
        from retail_search.final import verify
        from retail_search.audit import audit

        def sample(key, n, seed):
            return dict(n=n, seed=seed, dps=10000 if key < 2 else 1000, se=100 / n**0.5)

        limits = m.budgets("both")
        run = verify(range(5), sample, limits, 700, split=True)
        self.assertEqual(
            [r["limit"] for r in run["rounds"]], [500, 2000, 10000, 20000, 40000]
        )
        self.assertEqual(run["remaining"], [0, 1])
        self.assertFalse(run["resolved"])
        self.assertEqual(run["fights"], 2 * 40000 + 3 * 500)
        self.assertGreater(
            run["z"], verify(range(5), sample, m.LIMITS, 700, split=True)["z"]
        )
        audit(run, limits, 700, split=True)
        with self.assertRaises(ValueError):
            audit(run, m.LIMITS, 700, split=True)

    def test_runes_survive_search_and_confirmation(self):
        import paired_confirm

        key = m.BUILDS["omnium"]
        runes = "omnium_talents=" + m.marks_batch.RUNES
        self.assertEqual(profile("omnium"), profile("radiant_edge") + [runes])
        self.assertEqual(key["talents"], m.BUILDS["radiant_edge"])
        self.assertEqual(key["omnium_talents"], m.marks_batch.RUNES)
        self.assertEqual(
            [b for b, v in paired_confirm.p.m.BUILDS.items() if v == key], ["omnium"]
        )
        with patch.object(
            m.subprocess, "check_output", return_value="200 1 6000\n"
        ) as call:
            m.predict_rows([[295, 580, 840, 760, 220]], "omnium", 310099999)
        self.assertEqual(
            call.call_args.args[0][1:], [key["talents"], "6000", "310099999", runes]
        )

    def test_control_selection(self):
        import marks_batch as batch

        groups = [
            batch.controls(args)
            for args in (
                [],
                ["--rapid"],
                ["--extra"],
                ["--lock"],
                ["--trueshot"],
                ["--tensile"],
                ["--calling"],
                ["--passives"],
                ["--resets"],
                ["--fire"],
                ["--quiver"],
                ["--aim"],
                ["--explosive"],
                ["--kill"],
                ["--volley"],
                ["--vision"],
                ["--volume"],
                ["--finish"],
                ["--mid2-class"],
                ["--hero-seven"],
                ["--stars"],
                ["--moon"],
                ["--storm"],
                ["--armaments"],
                ["--chakram"],
                ["--omnium"],
            )
        ]
        names = [b for group, _ in groups for b in group]
        self.assertCountEqual(names, batch.BUILDS.keys())
        for name in names:
            self.assertEqual(
                any("tensile_bowstring:1" in s for s in profile(name)),
                name in batch.TENSILE,
            )
        with self.assertRaises(ValueError):
            batch.controls(["--trueshot", "--tensile"])

    def test_paired_variance(self):
        import sentinel_pairs as pairs

        equal = pairs.compare([1, 2, 4], [2, 3, 5])
        self.assertEqual(equal["paired_se"], 0)
        self.assertEqual(equal["difference"], -1)
        self.assertGreater(equal["independent_se"], 0)
        self.assertAlmostEqual(pairs.compare([1, 2, 3], [3, 2, 1])["variance_ratio"], 2)
        with self.assertRaises(ValueError):
            pairs.compare([1, 2, 3], [1, 2])

    def test_paired_jobs_before_and_after_json(self):
        import json
        import sentinel_pairs as pairs

        with patch.object(pairs, "BLOCKS", 3):
            grid = m.grid(pairs.BUILD)
            data = dict(
                seconds=1,
                talents=m.BUILDS[pairs.BUILD],
                rows=[
                    (
                        295,
                        131,
                        591,
                        *grid[k][1:],
                        pairs.SEED + i,
                        pairs.SIZE,
                        1000 + i + k,
                        1.0,
                    )
                    for i in range(3)
                    for k in pairs.KEYS
                ],
            )
            self.assertEqual(
                pairs.report(data), pairs.report(json.loads(json.dumps(data)))
            )
            data["rows"].reverse()
            with self.assertRaises(ValueError):
                pairs.report(data)

    def test_matched_groups(self):
        import sentinel_groups as g

        groups = list(g.experiments())
        self.assertEqual(len(groups), 6)
        seeds = set()
        data = []
        for exp in groups:
            for i in range(g.BLOCKS):
                self.assertNotIn(exp["seed"] + i, seeds)
                seeds.add(exp["seed"] + i)
            self.assertEqual(len({tuple(x) for x in exp["variants"]}), 5)
            self.assertTrue(all(sum(x) == 2400 for x in exp["variants"]))
            self.assertEqual(
                len({x[1] for x in exp["variants"]}), 5 if exp["axis"] else 1
            )
            blocks = [[100 + i + k for k in range(5)] for i in range(g.BLOCKS)]
            data.append(dict(**exp, seconds=1, n=g.SIZE, blocks=blocks))
        self.assertTrue(all(row[5] == 10 for row in g.report(data)))
        data[-1]["blocks"][0].pop()
        with self.assertRaises(ValueError):
            list(g.report(data))

    def test_group_gain_uses_middle_baseline(self):
        import sentinel_swaps as swaps
        import sentinel_groups as g

        groups = list(g.experiments())
        data = [
            dict(
                **exp,
                seconds=1,
                n=g.SIZE,
                blocks=[
                    [100 + i % 2, 101 + i % 2, 102 + i % 2, 103 + i % 2, 104 + i % 2]
                    for i in range(g.BLOCKS)
                ]
            )
            for exp in groups
        ]
        model = [[100.5, 101.5, 102.5, 103.5, 105.525] for exp in groups]
        for row in swaps.compare(data, model):
            self.assertAlmostEqual(row["mean_gain"], 0.25)
            self.assertEqual(row["model_leader"], 4)
