"""Mutate equipment identity and caching in a scratch copy of retail-market."""

from pathlib import Path
import tempfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "market-identities"))
import mutations as runner

runner.EDITS = [
    ("gnome_side", "catalog", '("gnome", 7, 2)', '("gnome", 7, 1)'),
    ("gnome_id", "catalog", '("gnome", 7, 2)', '("gnome", 9, 2)'),
    ("elune_side", "catalog", '("night_elf", 4, 2)', '("night_elf", 4, 1)'),
    ("elune_id", "catalog", '("night_elf", 4, 2)', '("night_elf", 3, 2)'),
    (
        "forget_mode",
        "catalog",
        "let race = retail_formulas::fury::profile::equipment_race(race);",
        "",
    ),
    ("wrap_cache", "intake", "1u64 << wearer.index()", "1u64 << (wearer.index() % 16)"),
]
if __name__ == "__main__":
    if sys.argv[1:] == ["--boundary"]:
        runner.EDITS = [
            (
                "same_level",
                "intake",
                "1u64 << wearer.index()",
                "1u64 << (wearer.index() % 15)",
            ),
            (
                "last_alias",
                "intake",
                "1u64 << wearer.index()",
                "1u64 << wearer.index().min(30)",
            ),
        ]
    with tempfile.TemporaryDirectory() as work:
        runner.run(Path(work))
