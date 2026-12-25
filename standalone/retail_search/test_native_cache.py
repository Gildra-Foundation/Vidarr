import sqlite3
import tempfile
import unittest
from pathlib import Path

from . import native_cache as cache
from .encounters import PRESETS


class NativeCache(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / "native.sqlite"
        self.options = dict(
            engine="build",
            profile="profile",
            spec=72,
            stage="screen",
            n=100,
            seed=34001,
            encounter=PRESETS["single"],
        )
        self.host = dict(level=17, setId=0, drivers=[])
        self.score = dict(n=100, seed=34001, dps=123456.78, se=23.45)

    def key(self, slot="trinket1", item=",id=121016", proof=None, **extra):
        return cache.identity(
            cache.signature(**{**self.options, **extra}),
            [(slot, item)],
            [proof or self.host, None],
        )

    def test_exact_key_isolates_combat_inputs_and_stages(self):
        key = self.key()
        for change in [
            dict(slot="trinket2"),
            dict(item=",id=121016,drop_level=43"),
            dict(engine="patch"),
            dict(profile="talents"),
            dict(spec=251),
            dict(stage="full"),
            dict(n=750),
            dict(seed=34002),
            dict(proof={**self.host, "level": 18}),
            dict(proof={**self.host, "drivers": [["equip", 123]]}),
        ]:
            self.assertNotEqual(key, self.key(**change))
        for phase in ["selected", "oracle", "trace", "confirm"]:
            with self.assertRaises(ValueError):
                self.key(stage=phase)

    def test_only_misses_run_and_invalid_entries_are_not_reused(self):
        signature = cache.signature(**self.options)
        calls = []

        def sample(keys):
            calls.extend(keys)
            return {k: self.score for k in keys}

        one = {"a": self.key()}
        two = {**one, "b": self.key(slot="trinket2")}
        for keys, missing in [(one, 1), (two, 1), (two, 0)]:
            scores, count = cache.execute(self.path, signature, keys, sample)
            self.assertEqual(count, missing)
            self.assertEqual(scores, {k: self.score for k in keys})
        self.assertEqual(calls, ["a", "b"])
        db = sqlite3.connect(self.path)
        with db:
            db.execute(
                """UPDATE measurements SET score='{"n":1,"seed":34001,"dps":1,"se":1}'"""
            )
        db.close()
        with self.assertRaisesRegex(ValueError, "invalid cached"):
            cache.execute(self.path, signature, one, sample)

    def test_failed_batch_never_publishes_partial_scores(self):
        signature = cache.signature(**self.options)
        keys = {"a": self.key(), "b": self.key(slot="trinket2")}
        with self.assertRaisesRegex(ValueError, "incomplete"):
            cache.execute(self.path, signature, keys, lambda _: {"a": self.score})
        _, count = cache.execute(
            self.path, signature, keys, lambda pending: {k: self.score for k in pending}
        )
        self.assertEqual(count, 2)

    def test_engine_fingerprint_changes_after_replacement(self):
        self.path.write_bytes(b"engine1")
        before = cache.engine_id(self.path)
        self.path.write_bytes(b"engine2")
        self.assertNotEqual(before, cache.engine_id(self.path))

    def test_repeat_requires_cache_hits_and_fresh_finalists(self):
        import json
        from .modern_trinkets import check_repeat

        cold, warm = self.path.parent / "cold", self.path.parent / "warm"
        cold.mkdir()
        warm.mkdir()
        for spec in (72, 251):
            for stage in cache.PHASES | {"selected", "oracle"}:
                name = f"trinkets-{spec}.{stage}.json"
                score = dict(scores={"+": self.score}, simulations=1, cacheHits=0)
                (cold / name).write_text(json.dumps(score))
                if stage in cache.PHASES:
                    score.update(simulations=0, cacheHits=1)
                (warm / name).write_text(json.dumps(score))
        self.assertEqual(len(check_repeat(cold, warm)), 16)
        final = warm / "trinkets-72.selected.json"
        original = json.loads(final.read_text())
        for change in (dict(cacheHits=1, simulations=0), dict(scores={})):
            final.write_text(json.dumps({**original, **change}))
            with self.assertRaisesRegex(ValueError, "mismatch"):
                check_repeat(cold, warm)
