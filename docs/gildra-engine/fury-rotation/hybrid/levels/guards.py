"""Generate positive and negative examples for the legacy level conversion."""

import itertools
from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
from levels import legacy, legacy_tables

cases = changes = 0
for drop, ids, level, offset, delta, era in itertools.product(
    [None, 81],
    [[], [10], [10, 10], [10, 11], [12]],
    [266, 267, 300],
    [0, 1],
    [0, 1],
    [0, 1, 2],
):
    config = (offset, level + delta, era)
    tables = ({10: {1}, 11: {2}}, {1: config, 2: config}, [(266, 60), (300, 77)])
    actual = legacy({"drop": drop, "bonuses": ids}, level, tables)
    accepted = (
        drop is None
        and ids in ([10], [10, 10])
        and level > 266
        and offset == delta == 0
        and era < 2
    )
    expected = {267: 61, 300: 77}[level] if accepted else level
    if actual != expected:
        raise AssertionError((drop, ids, level, config, actual, expected))
    cases += 1
    changes += actual != level

tables = legacy_tables()
for bonus, raw, expected in [
    (10289, 558, 79),
    (11942, 597, 86),
    (11943, 600, 86),
    (11944, 603, 86),
]:
    if legacy({"drop": None, "bonuses": [bonus]}, raw, tables) != expected:
        raise AssertionError(bonus)
print("generated", cases, "changed", changes, "preserved", cases - changes, "real", 4)
