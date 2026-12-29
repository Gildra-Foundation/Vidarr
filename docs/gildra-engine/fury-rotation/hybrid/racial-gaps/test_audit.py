"""Mutation and invariant checks on local, in-memory copies of the input."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

import audit


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        engine = Path(sys.argv[1])
        cls.util = (engine / "util/util.cpp").read_text()
        cls.names, _, _ = audit.races(cls.util)
        dbc = engine / "dbc/generated"
        cls.racial = (dbc / "racial_spells.inc").read_text()
        cls.warrior = audit.inventory(cls.racial, cls.names)
        cls.apl = (audit.F / "apl.tsv").read_text()
        cls.spells, cls.effects, cls.labels = audit.extract(dbc)
        with (audit.F / "data/spells.jsonl").open() as fp:
            cls.ids = {json.loads(row)["id"] for row in fp}

    def test_signed_masks_and_word_boundaries(self):
        for i in range(1, 129):
            words = [0, 0]
            word, bit = divmod(i - 1, 64)
            words[word] = 1 << bit if bit < 63 else -(1 << 63)
            selected = [j for j in range(1, 129) if audit.accepts(*words, j)]
            self.assertEqual(selected, [i])
            self.assertTrue(audit.accepts(-1, -1, i) and audit.accepts(0, 0, i))

    def test_mask_is_not_client_id(self):
        mask = (1309324210, -1440044374)
        self.assertTrue(audit.accepts(*mask, 13))
        self.assertFalse(audit.accepts(*mask, 35))

    def test_changed_pandaren_food_id(self):
        lines = self.racial.splitlines()
        idx = next(j for j, r in enumerate(lines) if "Epicurean" in r)
        lines[idx] = lines[idx].replace("107072", "1107072")
        with self.assertRaises(ValueError):
            audit.inventory("\n".join(lines), self.names)

    def test_new_action_and_changed_rage_boundary(self):
        for mutant in (
            self.apl.replace("rage<80", "rage<=80"),
            self.apl + "\n72\t141\tdefault\t+=\thaymaker\t-\n",
        ):
            with self.subTest(), self.assertRaises(ValueError):
                audit.apl(mutant, self.warrior)

    def test_changed_effects(self):
        for key, index, value in [
            ((291628, 1), 2, "472"),
            ((365575, 1), 7, "2"),
            ((76856, 3), 5, "1.0"),
            ((6562, 1), -1, "32"),
            ((154746, 1), 8, "0"),
        ]:
            changed = deepcopy(self.effects)
            changed[key][index] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit.check_reuse(self.spells, changed, self.labels, self.ids)

    def test_label_overlap(self):
        changed = set(self.labels)
        changed.pop()
        changed.add(76856)
        with self.assertRaisesRegex(ValueError, "label 621"):
            audit.check_reuse(self.spells, self.effects, changed, self.ids)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]], verbosity=2)
