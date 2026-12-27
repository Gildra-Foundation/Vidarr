import json
from pathlib import Path
import tempfile
import unittest
from .fury_screen import offers
from .fury_rank import retained


class FuryScreen(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.name = "eu.fury-warrior"
        v = dict(
            key="k",
            change=dict(
                itemId=1, bonusIds=[20, 21], modifiers=[dict(type=9, value=70)]
            ),
        )
        (self.root / (self.name + ".input.json")).write_text(
            json.dumps(dict(variants=[v]))
        )

    def stream(self, price=10, remove=False):
        path = self.root / "rows"
        path.write_text(
            json.dumps(
                [
                    self.name,
                    42,
                    "k",
                    1,
                    [[7, price, 1], [9, price, 1]],
                    [["TRINKET_2", remove, [123], []]],
                ]
            )
        )
        return list(offers(self.root, path))

    def test_exact_slot(self):
        [(cmd, row)] = self.stream()
        self.assertEqual(
            cmd, "trinket2=,id=1,source=local,drop_level=70,bonus_id=20/21"
        )
        self.assertEqual(row[2], [7, 10, 1])

    def test_refuse_unusable(self):
        with self.assertRaises(ValueError):
            self.stream(price=12500001)
        with self.assertRaises(ValueError):
            self.stream(remove=True)

    def test_simultaneous_losses(self):
        self.assertEqual(
            retained("1\n", [("TRINKET_1", "a"), ("MAIN_HAND", "b"), ("WRIST", "c")]),
            "1 0 344 0 331 0\n",
        )
