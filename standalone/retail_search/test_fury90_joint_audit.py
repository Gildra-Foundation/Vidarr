from pathlib import Path
import json
from tempfile import TemporaryDirectory
from unittest import TestCase

from .fury90_joint_audit import check_final, checked
from .fury90_outfits import Outfit
from .fury90_picker import SCREEN_SEED
from .test_fury90_picker import pick


class Replay(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_require_control_and_complete_native_routing(self):
        folder = self.root / "fallback"
        folder.mkdir()
        (self.root / "rust.jsonl").write_text(
            json.dumps(dict(commands=[], dps=10, base=10, n=10))
        )
        plan = Outfit((pick("HEAD", 1),), ())
        jobs = {plan.commands: plan}

        def save(seed=SCREEN_SEED, base=100, levels=(100,)):
            (folder / "scores.jsonl").write_text(
                "\n".join(
                    json.dumps(
                        dict(
                            commands=k,
                            dps=100,
                            base=base,
                            n=20,
                            seed=seed,
                            levels=levels if k else [],
                        )
                    )
                    for k in ((), plan.commands)
                )
            )

        save()
        native, rust = checked(self.root, jobs, True)
        self.assertIn(plan.commands, native)
        self.assertNotIn(plan.commands, rust)
        for kwargs in ({"seed": 1}, {"base": 97}, {"levels": [90]}):
            save(**kwargs)
            with self.assertRaises(ValueError):
                checked(self.root, jobs, True)
        with self.assertRaises(ValueError):
            checked(self.root, {}, True)

    def test_deck_transition_must_match_the_replayed_job(self):
        from unittest.mock import Mock

        policy = Mock()
        policy.resolve.return_value = None
        deck = Mock()
        deck.inputs.return_value = "with-deck"
        plan = Outfit((pick("TRINKET_1", 1),), ())
        jobs = {plan.commands: plan}
        (self.root / "rust.jsonl").write_text(
            "\n".join(
                json.dumps(dict(commands=k, dps=10, base=10, n=10))
                for k in ((), plan.commands)
            )
        )
        times = self.root / "screen-times.json"
        times.write_text(json.dumps(dict(native_jobs=0, recovered=0, hunt=1)))
        checked(self.root, jobs, True, policy=policy, hunt=deck)
        times.write_text(json.dumps(dict(native_jobs=0, recovered=1, hunt=0)))
        with self.assertRaises(ValueError):
            checked(self.root, jobs, True, policy=policy, hunt=deck)

    def test_rebuild_ranks_including_equipped_on_ties(self):
        path = self.root / "choices.jsonl"
        scope = ("EU", 3)
        market = {}
        scores = {}
        rows = []
        for i in range(6):
            plan = (
                Outfit((pick("HEAD", i),), (("HEAD", "lot", i, i),))
                if i
                else Outfit((), ())
            )
            if i:
                market[plan.commands] = plan
            scores[plan.commands] = {"dps": 100}
            rows.append(
                dict(
                    **plan.receipt(scope),
                    rank=i,
                    total=plan.cost,
                    commands=plan.commands,
                    selected=not i,
                    first=1,
                    second=1,
                    dps=100
                )
            )

        def replay(data):
            path.write_text("\n".join(map(json.dumps, data)))
            return check_final(path, {scope: market}, {}, {}, scores)

        self.assertEqual(replay(rows), {scope: ()})
        for altered in (
            rows[:-1],
            rows + [rows[0]],
            [dict(rows[0], selected=False), *rows[1:]],
            [*rows[:-1], dict(rows[-1], total=0)],
        ):
            with self.assertRaises(ValueError):
                replay(altered)
