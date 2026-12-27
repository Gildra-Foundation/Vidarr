import unittest
from .fury_slot_audit import select


class Controls(unittest.TestCase):
    def test_select_independent_of_order_with_aliases_and_fallback(self):
        rows = [
            (key, [1, key, (10 + i, price, 1), "HEAD", i])
            for i, (key, price) in enumerate(
                [
                    ("expensive", 15),
                    ("cheap", 12),
                    ("mid", 7),
                    ("low", 9),
                    ("effect", 18),
                ]
            )
        ]
        rows.append(("cheap", [1, "cheap", (24, 5, 1), "HEAD", 1]))
        levels = dict(expensive=300, cheap=300, mid=200, low=100, effect=400)
        reasons = dict.fromkeys(levels, ())
        reasons["effect"] = ("native_handler",)
        expected = list(select(rows, reasons, levels))
        self.assertEqual(list(select(reversed(rows), reasons, levels)), expected)
        self.assertEqual([r["cmd"] for r in expected], ["mid", "cheap"])
        self.assertEqual(expected[-1]["auction"], 24)
