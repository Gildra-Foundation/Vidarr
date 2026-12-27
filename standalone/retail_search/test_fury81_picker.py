import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import fury81_hybrid as hybrid
from .fury81_picker import shortlist, summarize
from .fury81_screen import commands


def gear():
    plain = dict(gildra_no_item_effects=True, set_id=0, unknown_bonus_count=0)
    return {
        **{str(i): plain.copy() for i in range(15)},
        "trinket1": dict(
            id=251883,
            ilevel=133,
            set_id=0,
            unknown_bonus_count=0,
            gildra_item_spells_v1=[1253327, 1, 0, -1, -1],
            gildra_item_handlers_v1=[1253327, 0, 0, 0],
        ),
    }


def offer(n):
    return dict(parts=[dict(slot="neck", change=dict(itemId=n))], cost=n)


class FreshPicker(unittest.TestCase):
    def setUp(self):
        self.rows = [offer(i) for i in range(1, 8)]
        self.keys = [commands(r) for r in self.rows]
        self.scores = {k: dict(dps=i, se=1) for i, k in enumerate(self.keys, 1)}
        self.market = dict(snapshot="test", realm=1, rows=self.rows)

    def test_force_every_unscored_receipt_on_top_of_five(self):
        forced = {self.keys[0]}
        del self.scores[self.keys[0]]
        self.rows.append({**self.rows[-1], "cost": 50})
        groups, exact = shortlist([self.market] * 2, self.scores, forced)
        self.assertEqual(exact, {*self.keys[2:], self.keys[0]})
        self.assertEqual(groups[0][1][self.keys[-1]]["cost"], 7)
        self.assertIn((), groups[0][1])
        self.assertEqual(len(groups), 2)
        with self.assertRaises(ValueError):
            shortlist([self.market], self.scores, set())
        with self.assertRaises(ValueError):
            shortlist([self.market], self.scores, {*forced, self.keys[-1]})

    def test_equipped_and_fallback_can_win(self):
        selections, exact = shortlist([self.market], {}, set(self.keys))
        self.assertEqual(exact, set(self.keys))
        self.scores[()] = dict(dps=7, se=1)
        result = summarize(selections, self.scores, exact)[0]
        self.assertEqual(
            (result["receipt"], result["copper"], result["checked"]), ("owned", 0, 8)
        )
        self.scores[self.keys[0]]["dps"] = 8
        self.assertEqual(summarize(selections, self.scores, exact)[0]["copper"], 1)

    def test_reject_foreign_trinket_or_unknown_effect(self):
        items = gear()
        self.assertTrue(hybrid.accepts(items))
        items["trinket1"]["ilevel"] += 1
        self.assertFalse(hybrid.accepts(items))
        items = gear()
        items["4"]["gildra_no_item_effects"] = False
        self.assertFalse(hybrid.accepts(items))
        jobs = dict(zip(self.keys, self.rows, strict=True))
        for retained in (items, {}, gear()):
            inputs, failures = hybrid.partition(jobs, {}, retained)
            self.assertFalse(inputs)
            self.assertEqual(failures.keys(), jobs.keys())
        inputs, failures = hybrid.partition(
            jobs,
            {json.dumps(dict(itemId=1)): dict(gildra_no_item_effects=False)},
            gear(),
        )
        self.assertFalse(inputs)
        self.assertEqual(failures[self.keys[0]], "unverified replacement metadata")

    def test_proc_columns_are_required(self):
        with patch.object(
            hybrid.subprocess, "check_output", return_value="total 123 1 20\n"
        ):
            with self.assertRaises(ValueError):
                hybrid.calculate("unused", {(): "actor\n"}, 20, 1)

    def test_broken_engine_routes_every_input_to_confirmation(self):
        jobs = dict(zip(self.keys, self.rows, strict=True))
        with TemporaryDirectory() as out, patch.object(
            hybrid, "reference", return_value=(gear(), [])
        ), patch.object(hybrid, "partition", return_value=(jobs, {})), patch.object(
            hybrid, "aggregate", return_value="input"
        ), patch.object(
            hybrid, "calculate", side_effect=OSError
        ):
            scores, forced = hybrid.predict(None, None, jobs, {}, Path(out))
            self.assertEqual(scores, {})
            self.assertEqual(forced, set(jobs))
            self.assertEqual(
                len((Path(out) / "screen.jsonl").read_text().splitlines()), len(jobs)
            )

    def test_only_byte_identical_actors_are_grouped(self):
        rows = {"one": "full 1\n", "duplicate": "full 1\n", "other": "full 2\n"}

        def simulate(exe, actors, n, seed):
            self.assertEqual(len(actors), 2)
            return {k: dict(dps=i) for i, k in enumerate(actors)}

        with patch.object(hybrid, "calculate", side_effect=simulate):
            result = hybrid.grouped(None, rows)
        self.assertEqual(result["one"], result["duplicate"])
        self.assertNotEqual(result["other"], result["one"])
