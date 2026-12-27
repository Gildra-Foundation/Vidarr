from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import fury90_screen as native

SHOULDER = "shoulder=gildra_candidate,id=42727,source=local,content_tuning=1734"
RING = "finger1=,id=272150,bonus_id=12850/13668,gem_id=240856,enchant_id=8025"


def gear(command):
    return dict(
        id=int(native.fields(command)["id"]),
        ilevel=15,
        required_level=28,
        unknown_bonus_count=0,
        content_tuning_known=True,
        redirected_stats_known=True,
        encoded_item=command.split("=", 1)[1],
    )


class FuryArmoryScreen(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lines, cls.equipped, cls.consumes = native.profile()

    def test_jade_override_applies_only_to_retained_host(self):
        self.assertIn(",stats=", self.equipped["shoulders"])
        swap = native.changes((SHOULDER, RING), self.equipped)
        self.assertEqual(list(swap), ["shoulders", "finger1"])
        self.assertNotIn(",stats=", swap["shoulders"])
        original = {slot: gear(cmd) for slot, cmd in self.equipped.items()}
        actual = original | {slot: gear(cmd) for slot, cmd in swap.items()}
        self.assertEqual(native.check_gear(actual, swap, original), [15, 15])
        for slot in ("shoulders", "finger1", "legs"):
            changed = actual | {
                slot: dict(
                    actual[slot],
                    encoded_item=actual[slot]["encoded_item"] + ",stats=1str",
                )
            }
            with self.assertRaises(ValueError):
                native.check_gear(changed, swap, original)
        with self.assertRaises(ValueError):
            native.check_gear(actual | {"finger1": original["finger1"]}, swap, original)

    def test_reject_ambiguous_or_non_gear_settings(self):
        for job in (
            (SHOULDER, SHOULDER.replace("shoulder=", "shoulders=")),
            ("seed=123",),
            (RING + "\nseed=1",),
            (RING + ",stats=9str",),
            (SHOULDER + ",id=1",),
            (self.equipped["head"] + "9",),
        ):
            with self.subTest(job=job), self.assertRaises(ValueError):
                native.changes(job, self.equipped)

    def test_ordered_context_and_bonus_serialization(self):
        swap = native.changes(
            ("wrist=gildra_candidate,id=123,context=22,bonus_id=33/1",), self.equipped
        )
        item = gear("wrists=foo,id=123,bonus_id=1/33")
        self.assertEqual(native.check_gear({"wrists": item}, swap, None), [15])
        with self.assertRaises(ValueError):
            native.check_gear({"wrists": dict(item, unknown_bonus_count=1)}, swap, None)

    def fake_reports(self, drift=False):
        @contextmanager
        def emit(binary, out, lines, batch):
            opts = dict(
                iterations=6,
                threads=1,
                max_time=120,
                vary_combat_length=0,
                fixed_time=True,
                desired_targets=1,
                optimal_raid=1,
                fight_style="Patchwerk",
                deterministic=int(batch),
                target_error=0,
                seed=93 if batch else 42,
                dbc=dict(version_used="Live", Live=dict(build_level=69587)),
            )
            self.assertIn("seed=42", lines)
            self.assertIn("iterations=6", lines)
            self.assertIn(f"deterministic={int(batch)}", lines)
            for slot in self.equipped:
                self.assertEqual(sum(x.startswith(slot + "=") for x in lines), 1)

            def sim(changes, seed):
                actor = dict(
                    race="maghar_orc",
                    level=90,
                    specialization="Fury Warrior",
                    role="attack",
                    talents=next(
                        x.partition("=")[2] for x in lines if x.startswith("talents=")
                    ),
                    gear={s: gear(c) for s, c in (self.equipped | changes).items()},
                    **self.consumes,
                    collected_data=dict(
                        fight_length=dict(min=120, max=120),
                        dps=dict(count=5, mean=80 if changes else 100, mean_std_dev=2),
                        buffed_stats=dict(
                            stats=dict(zip(native.RATINGS, [599, 976, 1174, 181]))
                        ),
                    ),
                )
                return dict(
                    no_networking=True,
                    git_revision="18428cd",
                    sim=dict(options=dict(opts, seed=seed), players=[actor]),
                )

            with TemporaryDirectory(dir=out) as folder:
                path = Path(folder)
                child = native.changes((SHOULDER, RING), self.equipped)
                selected = {} if batch or RING not in lines else child
                parent = sim(selected, opts["seed"] + int(drift and not batch))
                if any(line.startswith("profileset.") for line in lines):
                    self.assertIn('profileset."row1"+=' + child["shoulders"], lines)
                    self.assertIn('profileset."row1"+=' + RING, lines)
                    results = []
                    for i, updates in enumerate(({}, child)):
                        result = sim(updates, 93 + int(drift))
                        results.append(
                            dict(
                                name=f"row{i}",
                                iterations=6,
                                mean=80 if i else 100,
                                mean_stddev=2,
                            )
                        )
                        (path / f"row{i}.json").write_text(json.dumps(result))
                    parent["sim"]["profilesets"] = dict(results=results[::-1])
                (path / "report.json").write_text(json.dumps(parent))
                yield path

        return emit

    def call(self, method, out, drift=False):
        job = (SHOULDER, RING)
        with patch.object(native.Native, "verify"), patch.object(
            native, "execute", self.fake_reports(drift)
        ):
            return method(out.parent, out, iter((job, (), job)), 5, 42, 1)

    def test_independent_screen_and_confirmation_with_no_cache(self):
        with TemporaryDirectory() as tmp:
            for fn in (native.screen, native.confirm):
                out = Path(tmp) / fn.__name__
                data = self.call(fn, out)
                self.assertEqual(set(data), {(), (SHOULDER, RING)})
                self.assertEqual(
                    data[(SHOULDER, RING)],
                    dict(base=100, dps=80, se=2, n=5, levels=[15, 15], seed=42),
                )
                self.assertEqual(data[()]["levels"], [])
                self.assertEqual(
                    len((out / "scores.jsonl").read_text().splitlines()), 2
                )
                with self.assertRaises(FileExistsError):
                    self.call(fn, out)

    def test_seed_drift_never_publishes_scores(self):
        with TemporaryDirectory() as tmp:
            for fn in (native.screen, native.confirm):
                out = Path(tmp) / fn.__name__
                with self.assertRaises(ValueError):
                    self.call(fn, out, True)
                self.assertFalse((out / "scores.jsonl").exists())
