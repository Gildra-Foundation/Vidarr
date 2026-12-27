import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from .fury90_import import SLOTS
from .fury90_inputs import Placement
from .fury90_outfits import Outfit, fixed, verify_levels
from .fury90_picker import predict, ratios, shortlist


def pick(slot, n, cost=1):
    return Placement(
        slot,
        str(n),
        f"{slot}=item{n}",
        100,
        ((cost, n),),
        dict(itemId=n, uniqueEquipped=True),
        None,
    )


class Outfits(unittest.TestCase):
    def test_pairs_and_all_depths(self):
        offers = [pick(slot, i) for i, slot in enumerate(SLOTS, 1)]
        rows = list(fixed([], offers))
        self.assertEqual(len([v for v in rows if len(v.picks) == 2]), 120)
        self.assertEqual(set(len(v.picks) for v in rows), set(range(1, 17)))
        self.assertEqual(max(v.cost for v in rows), 16)
        self.assertTrue(all(v.inputs(None) is None for v in rows))

    def test_unique_conflict_resolved_by_joint_purchase(self):
        left = pick("FINGER_1", 1)
        right = pick("FINGER_2", 2)
        base = [dict(left.equip, slotType="FINGER_2")]
        offers = [
            pick(slot, i)
            for i, slot in enumerate(SLOTS, 3)
            if not slot.startswith("FINGER_")
        ]
        rows = list(fixed(base, [left, right, *offers]))
        self.assertNotIn((left,), [row.picks for row in rows])
        self.assertIn((left, right), [row.picks for row in rows])

    def test_preserve_exact_level_order(self):
        picks = pick("NECK", 1), pick("CHEST", 2)
        outfit = Outfit(picks, ())
        self.assertEqual(outfit.commands, ("CHEST=item2", "NECK=item1"))
        verify_levels(outfit, dict(levels=[100, 100]))
        with self.assertRaises(ValueError):
            verify_levels(outfit, dict(levels=[100, 90]))
        with self.assertRaises(ValueError):
            ratios({outfit.commands: outfit}, {(): dict(dps=100, base=100)})

    def test_cost_tie_and_stock(self):
        rows = {}
        for i in range(1, 6):
            offer = pick("HEAD", i)
            o = Outfit((offer,), (("HEAD", str(i), i, i),))
            rows[o.commands] = o
        scores = {k: (0.8 if i == 0 else 0.9) for i, k in enumerate(rows)}
        self.assertEqual(list(shortlist({0: rows}, scores, 2)[0]), list(rows)[1:3])

    def test_route_entire_outfit_to_native(self):
        plan = Outfit((pick("HEAD", 1), pick("NECK", 2)), ())
        with TemporaryDirectory() as d, patch(
            "retail_search.fury90_picker.score", return_value=[99999]
        ) as rust, patch("retail_search.fury90_picker.screen") as sim:
            sim.return_value = {
                (): dict(base=100, dps=100),
                plan.commands: dict(dps=85, base=100, levels=[100, 100]),
            }
            result = predict(
                Path(d), Path(d) / "out", {plan.commands: plan}, Path("exe"), 1, 10
            )
            self.assertEqual(result, {plan.commands: 0.85})
            self.assertEqual(len(rust.call_args.args[2]), 1)
            self.assertEqual(list(sim.call_args.args[2]), [plan.commands])
            self.assertEqual(sim.call_args.args[3], 20)

    def test_hunt_requires_a_supported_whole_outfit(self):
        import json
        from unittest.mock import Mock

        deck = Outfit((pick("TRINKET_1", 1),), ())
        pair = Outfit((*deck.picks, pick("HEAD", 2)), ())
        jobs = {p.commands: p for p in (deck, pair)}
        hunt = Mock()
        hunt.inputs.side_effect = ["with-deck", None]
        with TemporaryDirectory() as d, patch(
            "retail_search.fury90_picker.score", return_value=[100, 103]
        ) as rust, patch("retail_search.fury90_picker.screen") as sim:
            out = Path(d) / "out"
            sim.return_value = {
                (): dict(base=100, dps=100),
                pair.commands: dict(dps=85, base=100, levels=[100, 100]),
            }
            result = predict(Path(d), out, jobs, Path("exe"), 1, 10, hunt=hunt)
            self.assertEqual(result, {deck.commands: 1.03, pair.commands: 0.85})
            self.assertEqual(list(rust.call_args.args[2])[-1], "with-deck")
            self.assertEqual(list(sim.call_args.args[2]), [pair.commands])
            self.assertEqual(
                json.loads((out / "screen-times.json").read_bytes())["hunt"], 1
            )

    def test_split_reference_compares_control_fields_without_serialization_key(self):
        import json
        from .fury90_picker import native

        plan = Outfit((pick("HEAD", 1),), ())
        base = dict(n=20, seed=207121, base=100, dps=100, levels=[])
        with TemporaryDirectory() as d, patch(
            "retail_search.fury90_picker.screen"
        ) as sim:
            path = Path(d) / "scores.jsonl"
            path.write_text(
                json.dumps(dict(base, commands=[]))
                + "\n"
                + json.dumps(dict(base, commands=plan.commands, dps=80, levels=[100]))
                + "\n"
            )
            sim.return_value = {(): base}
            args = (Path(d), Path(d), {plan.commands: plan}, 2, Path(d))
            self.assertEqual(native(*args), {plan.commands: 0.8})
            sim.return_value = {(): dict(base, dps=101)}
            with self.assertRaises(ValueError):
                native(*args)

    def test_batch_shapes(self):
        from .fury90_screen import batch_width

        self.assertEqual(batch_width(852, 4), 64)
        self.assertEqual(batch_width(852, 4, True), 54)
        for workers in (1, 2, 4, 6, 8):
            for count in (0, 1, 255, 256, 257, 800, 852, 15794):
                width = batch_width(count, workers, True)
                self.assertTrue(1 <= width <= 64)
                self.assertLessEqual(
                    (count + width - 1) // width,
                    workers * max(1, -(-count // (64 * workers))),
                )
