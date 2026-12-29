"""Mutate one decision at a time in a scratch copy of retail-market."""

from pathlib import Path
import tempfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "market-identities"))
import mutations as runner

runner.EDITS = [
    ("wrong_draenei_side", "catalog", '("draenei", 11, 2)', '("draenei", 11, 1)'),
    (
        "client_dracthyr",
        "catalog",
        '("dracthyr_horde", 16, 1)',
        '("dracthyr_horde", 70, 1)',
    ),
    (
        "alliance_alias",
        "catalog",
        '("dracthyr_alliance", 17, 2)',
        '("dracthyr_alliance", 16, 2)',
    ),
    (
        "neutral_alias",
        "catalog",
        '("pandaren_alliance", 25, 2)',
        '("pandaren_alliance", 24, 2)',
    ),
    (
        "neutral_horde",
        "catalog",
        '("pandaren_horde", 26, 1)',
        '("pandaren_horde", 26, 0)',
    ),
    ("lose_sign_bit", "catalog", '("kul_tiran", 32, 2)', '("kul_tiran", 31, 2)'),
    ("neutral_loose", "catalog", "[24., 25., 26.]", "[24., 25., 24.]"),
    ("wrap_cache", "intake", "1u64 << wearer.index()", "1u64 << (wearer.index() % 16)"),
]
if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        runner.run(Path(work))
