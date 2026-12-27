import unittest
from .fury_joint import joint
from .fury_combinations import BUDGET


def offer(slot, item, lot, price):
    return dict(
        realm=1,
        parts=[[slot, "key", lot, price, item]],
        cost=price,
        ratio=1,
        commands=[slot + "=" + str(item)],
    )


class Joint(unittest.TestCase):
    def test_budget_and_single_unit_lots(self):
        rows = [
            offer("MAIN_HAND", 1, 1, 1),
            offer("OFF_HAND", 1, 1, 1),
            offer("HEAD", 2, 1, 2),
            offer("WAIST", 3, 2, 2),
            offer("FEET", 4, 3, BUDGET - 3),
            offer("BACK", 5, 4, BUDGET),
        ]
        r = joint(rows, 16, None)
        self.assertEqual(len(r["parts"]), 3)
        self.assertEqual(r["cost"], BUDGET)
        self.assertEqual({part[2] for part in r["parts"]}, {1, 2, 3})
        self.assertEqual(r["commands"], ["FEET=4", "MAIN_HAND=1", "WAIST=3"])

    def test_no_mixed_realms_or_duplicate_slots(self):
        rows = [offer("HEAD", 1, 1, 1), offer("HEAD", 2, 2, 2), offer("BACK", 3, 3, 3)]
        with self.assertRaisesRegex(ValueError, "not enough"):
            joint(rows, 3, 0)
        rows.append(dict(offer("WAIST", 4, 4, 4), realm=2))
        with self.assertRaisesRegex(ValueError, "invalid single"):
            joint(rows, 3, 0)

    def test_receipt_must_cover_actual_commands_and_price(self):
        import json
        import tempfile
        from hashlib import sha256
        from pathlib import Path
        from .fury_joint_combat import purchases

        row = dict(
            realm=7, kind="joint", parts=[1, 2, 3], commands=["a", "b", "c"], cost=123
        )
        line = json.dumps(row)
        check = dict(
            index=0,
            realm=7,
            kind="joint",
            priceVerified=True,
            compatible=True,
            cost=123,
            levels=[1, 1, 1],
            receipt=sha256(line.encode()).hexdigest(),
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "joint.jsonl").write_text(line + "\n")
            (root / "verified.jsonl").write_text(json.dumps(check) + "\n")
            self.assertEqual(list(purchases(root)), [(row, check)])
            for stale in (dict(row, cost=124), dict(row, commands=["a", "b", "x"])):
                (root / "joint.jsonl").write_text(json.dumps(stale) + "\n")
                with self.assertRaisesRegex(ValueError, "unverified receipt"):
                    list(purchases(root))
