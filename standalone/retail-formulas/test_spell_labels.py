import unittest
from extract import effect


class LabelTargets(unittest.TestCase):
    def test_explicit_and_labeled_targets(self):
        row = effect(
            """13 (id=1040381) : Apply Aura (6) | Apply Percent Modifier w/ Label (218): Spell Direct Amount (0)
                   Base Value: 137 | Scaled Value: 137 | Misc Value 2: 4040 (Label) | Target: Self (1)
                   Affected Spells (Label): Mind Blast (8092)
                   Affected Spells: Mind Blast (8092), Smite (585)
Description: Ignored (42)"""
        )
        self.assertEqual(row["targets"], [585, 8092])
