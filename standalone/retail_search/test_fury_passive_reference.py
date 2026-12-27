import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import fury_passive_reference as ref


class PassiveReference(TestCase):
    def test_isolate_each_effect_and_restore_defaults(self):
        args = ["armory.simc", "deterministic=0", "report_details=1"]
        base = dict(ref.scenarios(args, True))
        swaps = dict(ref.scenarios(args, False))
        self.assertEqual(list(swaps), ["lust", "combined", "raid", "native"])
        self.assertEqual(swaps, {name: base[name] for name in swaps})
        self.assertEqual(len(base), 9)
        self.assertEqual(base["native"], args)
        self.assertEqual(
            base["raid"], [*args, *(f"{k}=disabled" for k in ref.CONSUMABLES)]
        )
        self.assertEqual(
            base["lust"],
            [
                *args,
                "optimal_raid=0",
                *(f"{k}=disabled" for k in ref.CONSUMABLES),
                "override.bloodlust=1",
            ],
        )
        for name in ref.PASSIVE:
            self.assertEqual(base[name], [*base["lust"], f"override.{name}=1"])
        self.assertEqual(
            base["combined"],
            [*base["lust"], *(f"override.{name}=1" for name in ref.PASSIVE)],
        )

    def test_mark_must_cover_the_target_for_the_whole_fight(self):
        mark = dict(
            name="hunters_mark",
            spell=259556,
            duration=120,
            uptime=100,
            default_value=0.03,
        )
        target = {"buffs_constant": [mark]}
        self.assertEqual(
            ref.passive_uptimes("hunters_mark", {}, target)["hunters_mark_pct"], 100
        )
        for mode, actor, enemy in (
            ("hunters_mark", target, {}),
            ("lust", {}, target),
            ("hunters_mark", {}, {"buffs": [dict(mark, uptime=20)]}),
            ("hunters_mark", {}, {"buffs": [mark, mark]}),
            ("hunters_mark", {}, {"buffs": [dict(mark, default_value=0.05)]}),
            ("unknown", {}, {}),
        ):
            with self.assertRaises(ValueError):
                ref.passive_uptimes(mode, actor, enemy)

    def test_paired_results_still_match_the_archives(self):
        path = (
            Path(__file__).resolve().parents[2]
            / "docs/gildra-engine/fury-passive-simc-m73.csv"
        )
        with path.open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 37)
        ref.compare_baseline(rows)
        for mode in ("native", "lust"):
            bad = [dict(r, dps="0") if r["mode"] == mode else r for r in rows]
            with self.assertRaises(ValueError):
                ref.compare_baseline(bad)

    def test_resumes_only_identical_requests(self):
        with TemporaryDirectory() as tmp:
            cache = Path(tmp)

            def run(cmd, *, cwd, **kwargs):
                (Path(cwd) / "report.json").write_text('{"complete":true}')

            with patch.object(ref.subprocess, "run", side_effect=run) as execute:

                def sample(signature, mode, swap=""):
                    return ref.sample(
                        Path("simc"),
                        signature,
                        cache,
                        ["armory.simc", mode],
                        swap,
                        cache,
                    )

                self.assertEqual(sample("a", "lust"), {"complete": True})
                self.assertEqual(sample("a", "lust"), {"complete": True})
                self.assertEqual(execute.call_count, 1)
                sample("a", "raid")
                sample("a", "lust", "waist=foo")
                sample("b", "lust")
                self.assertEqual(execute.call_count, 4)
