import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import fury_slot_combat as fury
from .market_owned import requests


def stats(key, weapon=False, coated=False):
    row = [
        "72",
        "fury-warrior",
        key,
        "stats",
        "90",
        "90",
        "4",
        "2" if weapon else "4",
        "4",
        "1",
        "0",
    ]
    stats = [0] * 46
    stats[0] = 15 if weapon else 4
    stats[27:31] = [16, 16, 0, 0] if weapon and coated else [0] * 4
    stats[36] = 0 if weapon else 30
    rolls = [0, 0, 1.8, 0, 0.20182] if weapon else []
    return (
        " ".join(map(str, [*row, *stats, *rolls, "gear", 0, 0, 0, 0, 14, 0, 0, 1]))
        + "\n"
    )


class FurySlots(unittest.TestCase):
    def test_profile_has_reviewed_talents_and_no_donor_enhancements(self):
        actor = fury.control()
        text = fury.profile()
        self.assertIn("talents=" + actor["talents"], text)
        self.assertIn("race=dwarf", text)
        self.assertNotIn("omnium", text)
        self.assertNotIn("main_hand", text)
        with patch.object(
            fury, "actors", return_value=[dict(actor, talents="changed")]
        ):
            with self.assertRaises(ValueError):
                fury.control()

    def test_socket_metadata_does_not_duplicate_applied_stats(self):
        row = stats("HEAD").split()
        row[10] = "5248"
        row[11 + 27] = "11"
        self.assertEqual(fury.parse(row, 1, coated=False).ratings, (11, 0, 0, 0))
        row[-1] = "2"
        with self.assertRaises(ValueError):
            fury.parse(row, 1, coated=False)

    def test_tier_losses_and_oils_survive_multiple_changes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            slots = [x["slot"]["type"] for x in fury.control()["equipment"]]
            requests(root / "owned.txt")
            for name in ("base", "coated"):
                (root / f"{name}.txt").write_text(
                    "".join(
                        stats(slot, slot in fury.HANDS, name == "coated")
                        for slot in slots
                    )
                )
            changes = [("HEAD", "a"), ("CHEST", "b"), ("MAIN_HAND", "c")]
            (root / "rust.jsonl").write_text(
                "".join(
                    json.dumps(["eu.fury-warrior", 1, k, i, [], [[s, False, [], []]]])
                    + "\n"
                    for i, (s, k) in enumerate(changes, 1)
                )
            )
            answers = root / "answers.txt"
            answers.write_text("".join(stats(k, s in fury.HANDS) for s, k in changes))
            owned = root / "coated.txt"
            make = fury.build(owned, answers)
            before = make([]).split()
            after = make(changes).split()
            self.assertEqual(before[:14], after[:14])
            self.assertEqual(before[:4], ["32", "32", "0", "0"])
            self.assertEqual(after[4:8], ["15", "0.20182", "1800", "0.0"])
            self.assertEqual(before[14:17], ["271456", "271454", "271459"])
            self.assertEqual(after[14:17], ["1", "271454", "2"])
            self.assertEqual(make([]).split(), before)
            for invalid in [[changes[0]] * 2, [("HEAD", "c")]]:
                with self.assertRaises(ValueError):
                    make(invalid)
            owned.write_text((root / "base.txt").read_text())
            with self.assertRaisesRegex(ValueError, "oil mismatch"):
                fury.build(owned, answers)
