from contextlib import ExitStack
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import fury90_picker as picker
from .fury90_outfits import Outfit
from .test_fury90_picker import pick


class JointStage(TestCase):
    def test_selected_pairs_use_combat_for_both_refinements_and_final(self):
        def plan(picks):
            return Outfit(picks, tuple((p.slot, p.key, p.lots[0][1], 1) for p in picks))

        for use_rust in (False, True):
            singles = [plan((pick("HEAD", i),)) for i in range(1, 21)]
            pair = plan((pick("HEAD", 1), pick("HANDS", 21)))
            baseline = {p.commands: p for p in singles}

            def expand(root, out, groups, first, exe):
                self.assertEqual(len(first), 20)
                groups[("EU", 1)][pair.commands] = pair
                return {pair.commands: pair}, dict(count=1)

            def scores(jobs):
                return {key: 1.1 if key == pair.commands else 0.99 for key in jobs}

            def native(root, out, jobs, *args, **kwargs):
                return {
                    (): dict(dps=100, base=100, levels=[]),
                    **{
                        key: dict(dps=v * 100, base=100, levels=[100] * len(key))
                        for key, v in scores(jobs).items()
                    },
                }

            with TemporaryDirectory() as d, ExitStack() as stack:
                root = Path(d)

                def mock(name, **kwargs):
                    return stack.enter_context(patch(name, **kwargs))

                mock("sys.stdout", new=StringIO())

                def collect(root, out):
                    (out / "offers.jsonl").touch()
                    return {("EU", 1): dict(baseline)}, dict(baseline)

                mock("retail_search.fury90_picker.collect", side_effect=collect)
                mock("retail_search.fury90_joint.augment", side_effect=expand)
                sim = mock("retail_search.fury90_picker.screen", side_effect=native)
                rust = mock(
                    "retail_search.fury90_picker.predict",
                    side_effect=lambda *a, **k: scores(a[2]),
                )
                final = mock("retail_search.fury90_picker.confirm", side_effect=native)
                picker.run(
                    root,
                    root / "out",
                    "exe" if use_rust else None,
                    6,
                    None,
                    pairs="pairs",
                    refinement=1000 if use_rust else 200,
                )
                calls = rust.call_args_list if use_rust else sim.call_args_list
                self.assertEqual([len(c.args[2]) for c in calls], [20, 1, 16])
                self.assertIn(pair.commands, calls[-1].args[2])
                self.assertEqual(
                    calls[-1].args[5] if use_rust else calls[-1].args[3],
                    1000 if use_rust else 200,
                )
                self.assertEqual(len(final.call_args.args[2]), 5)
                self.assertEqual(final.call_args.args[3], 750)
                results = list(
                    map(
                        json.loads,
                        (root / "out/choices.jsonl").read_text().splitlines(),
                    )
                )
                self.assertEqual(len(results), 6)
                self.assertEqual(
                    [r["commands"] for r in results if r["selected"]],
                    [list(pair.commands)],
                )

    def test_disallow_cached_control_scores(self):
        with self.assertRaises(ValueError):
            picker.run(None, None, None, 6, "old", pairs="pairs")

    def test_schedule_a_heavier_fallback_stream_without_starving_rust(self):
        self.assertEqual(picker.split_workers(6, 16677, 852), 4)
        self.assertEqual(picker.split_workers(6, 1684, 1159), 5)
        self.assertEqual(picker.split_workers(1, 0, 500), 0)
        self.assertEqual(picker.split_workers(6, 10, 0), 0)
        self.assertEqual(picker.split_workers(6, 8000, 1), 1)
