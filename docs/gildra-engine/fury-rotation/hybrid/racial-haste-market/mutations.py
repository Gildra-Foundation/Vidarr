"""Mutate equipment identity fields and the widened cache on real M70 wearers."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "view-boundary"))
from mutations import BIT, VISITS, run

if __name__ == "__main__":
    run(
        [
            ("orc_side", "catalog", '("orc", 2, 1)', '("orc", 2, 2)'),
            ("troll_side", "catalog", '("troll", 8, 1)', '("troll", 8, 2)'),
            ("orc_id", "catalog", '("orc", 2, 1)', '("orc", 1, 1)'),
            ("troll_id", "catalog", '("troll", 8, 1)', '("troll", 7, 1)'),
            (
                "race_modulo_16",
                "catalog",
                "self.index() % RACES.len()",
                "self.index() % 16",
            ),
            (
                "out_of_order",
                "catalog",
                "        Self::Orc81,\n        Self::Troll81,",
                "        Self::Troll81,\n        Self::Orc81,",
            ),
            VISITS[0],
            ("wrap_cache_17", "intake", BIT, "1u64 << (wearer.index() % 17)"),
            ("wrap_cache_32", "intake", BIT, "1u64 << (wearer.index() % 32)"),
            ("clear_last_bit", "intake", BIT, "1u64 << wearer.index().min(34)"),
        ]
    )
