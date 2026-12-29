"""Perturb low-budget receipts after loading them, without invoking the engine."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import run
import verify

ROOT = run.HERE / "runs"


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scout = verify.load(ROOT / "scout", "audit-*.json")
        cls.plate = verify.load(ROOT / "plate", "plate-*.json")
        cls.ids = run.choose(cls.scout)
        jobs = [run.job(*run.CASES[i]) for i in cls.ids]
        swap = patch.object(verify.market, "JOBS", jobs)
        swap.start()
        cls.addClassCleanup(swap.stop)

    def test_choose_rejects_missing_or_misaddressed_markets(self):
        self.assertEqual(self.ids, [8, 17, 25, 33, 38, 44])
        with self.assertRaisesRegex(ValueError, "scout shape"):
            run.choose(self.scout[:-1])
        for field in ("snapshot", "realm", "budget"):
            with self.subTest(field=field):
                rows = deepcopy(self.scout)
                # The last unselected market must still be checked.
                rows[-1]["audit"][field] = -1
                with self.assertRaisesRegex(ValueError, "wrong market"):
                    run.choose(rows)

    def test_choose_uses_first_eligible_market_with_inclusive_limits(self):
        rows = deepcopy(self.scout)
        for row in rows:
            row["frozen"]["unique"] = 6
        # A first group with only six choices, an undersized actor or too
        # many choices must not suppress a later valid budget for that realm.
        for k, sizes in [
            (1, [5, 7, 7]),
            (2, [6, 25, 7]),
            (3, [7, 6, 6]),
            (4, [12, 12, 12]),
            (7, [6, 6, 24]),
        ]:
            for j, size in enumerate(sizes):
                rows[3 * k + j]["frozen"]["unique"] = size
        self.assertEqual(run.choose(rows), [3, 7])

    def inputs(self, i):
        """Construct a structural fixture. No claims about real control scores."""
        s = deepcopy(self.scout[3 * self.ids[i // 3] + i % 3])
        p = deepcopy(self.plate[i])
        c = deepcopy(s)
        seed, groups = run.SEEDS["control"], run.GROUPS["control"]
        c["frozen"].update(seed=seed, groups=groups)
        c["summary"] = {"stage": "control"}
        ranking = deepcopy(p["checked"]["ranking"])
        for row in ranking:
            row.pop("vs_leader")
            row["vs_pick"] = None
        c["control"] = dict(seed=seed, groups=groups, ranking=ranking)
        # Input 0 has exactly one option outside the five purchases. Give it
        # the winning score and a price exactly at the budget boundary.
        if i == 0:
            self.assertEqual(c["frozen"]["unique"], 7)
            (missing,) = set(range(7)) - {row["index"] for row in ranking}
            base = next(row["dps"] for row in ranking if row["index"] == 0)
            for row in ranking:
                row["contender"] = False
            ranking.insert(
                0,
                dict(
                    index=missing,
                    lots=[0, 7],
                    price=s["audit"]["budget"],
                    dps=2 * base,
                    se=0.0,
                    gain_pct=100.0,
                    se_pp=0.0,
                    contender=True,
                    vs_pick=None,
                ),
            )
        return s, p, c

    def test_outside_winner_is_counted_even_if_equipped_wins_the_shortlist(self):
        s, p, c = self.inputs(0)
        result = verify.inspect(s, p, c, 0, 0)
        winner = c["control"]["ranking"][0]["index"]
        self.assertEqual((result["outside"], result["best_position"]), (1, 0))
        self.assertEqual(
            (result["strict"], result["control"], result["best_purchase"]),
            (0, winner, winner),
        )
        self.assertEqual((result["missed_pp"], result["missed_001_pp"]), (100.0, 100.0))

    def test_receipt_must_match_scout_even_when_row_totals_agree(self):
        for stage in (1, 2):
            for field in (
                "distinct_inputs",
                "reasons",
                "profile",
                "forecast",
                "budget",
            ):
                with self.subTest(stage=stage, field=field):
                    records = self.inputs(0)
                    verify.inspect(*records, 0, 0)
                    r = records[stage]
                    audit = r["audit"]["audit"]
                    if field == "distinct_inputs":
                        audit["distinct_inputs"] += 1
                    elif field == "reasons":
                        reasons = audit["reasons"]
                        reasons["over_budget"] -= 1
                        reasons["head"] = reasons.get("head", 0) + 1
                        self.assertEqual(sum(reasons.values()), r["audit"]["rows"])
                    elif field == "profile":
                        r["actor"]["equipped_stats"][0][0] += 1
                    elif field == "forecast":
                        r["frozen"]["predictions"].reverse()
                    else:
                        r["audit"]["budget"] += 1
                    with self.assertRaises(ValueError):
                        verify.inspect(*records, 0, 0)

    def test_invalid_outside_purchase_and_control_stream_are_rejected(self):
        for edit in (
            "missing",
            "duplicate",
            "over_budget",
            "free",
            "no_lot",
            "negative",
            "twice",
            "third",
            "seed",
            "groups",
        ):
            with self.subTest(edit=edit):
                s, p, c = self.inputs(0)
                data = c["control"]
                rows = data["ranking"]
                if edit == "missing":
                    rows.pop(0)
                elif edit == "duplicate":
                    rows[0]["index"] = rows[1]["index"]
                elif edit == "over_budget":
                    rows[0]["price"] += 1
                elif edit == "free":
                    rows[0]["price"] = 0
                elif edit == "negative":
                    rows[0]["lots"] = [0, -5]
                elif edit == "twice":
                    rows[0]["lots"] = [5, 5]
                elif edit == "third":
                    rows[0]["lots"] = [0, 5, 6]
                elif edit == "no_lot":
                    rows[0]["lots"] = [0, 0]
                elif edit == "seed":
                    data["seed"] = p["checked"]["seed"]
                else:
                    data["groups"] = p["checked"]["groups"]
                with self.assertRaises(ValueError):
                    verify.inspect(s, p, c, 0, 0)

    def test_stock_and_total_price_come_from_physical_lots(self):
        rows = [{"lots": [19, 23], "price": 44}]
        verify.validate_buyouts(rows, {19: (19, 1), 23: (25, 1)})
        for bad in [
            {19: (19, 1)},
            {19: (19, 1), 23: (25, 0)},
            {19: (19, 1), 23: (None, 1)},
            {19: (19, 1), 23: (26, 1)},
        ]:
            with self.assertRaises(ValueError):
                verify.validate_buyouts(rows, bad)

    def test_no_outsiders_and_required_refinement(self):
        for edit in ("drop", "seed", "groups", "price", "leader", "pair_count"):
            with self.subTest(edit=edit):
                s, p, c = self.inputs(4)
                result = verify.inspect(s, p, c, 1, 1)
                self.assertEqual((result["outside"], result["refined"]), (0, 1))
                refined = p["refined"]
                if edit == "drop":
                    del p["refined"]
                    p["summary"] = dict(
                        stage="checked",
                        leader=p["checked"]["ranking"][0]["index"],
                        no_purchase=p["checked"]["ranking"][0]["index"] == 0,
                        unresolved=True,
                    )
                elif edit in ("seed", "groups"):
                    refined[edit] = p["checked"][edit]
                elif edit == "price":
                    next(r for r in refined["ranking"] if r["index"])["price"] -= 1
                elif edit == "leader":
                    refined["ranking"][-1]["vs_leader"]["index"] = -1
                else:
                    refined["contrasts"]["pair_count"] -= 1
                with self.assertRaises(ValueError):
                    verify.inspect(s, p, c, 1, 1)


if __name__ == "__main__":
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        ROOT = Path(sys.argv.pop(1))
    unittest.main()
