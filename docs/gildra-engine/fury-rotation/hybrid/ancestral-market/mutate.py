"""Recompile the actual Rust market for each single edit in isolation."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "view-boundary"))
from mutations import BIT, VISITS, run

if __name__ == "__main__":
    edits = []
    for name, compact, client, side in [
        ("dark_iron_dwarf", 12, 34, 2),
        ("maghar_orc", 14, 36, 1),
    ]:
        original = f'("{name}", {compact}, {side})'
        for key, race, faction in [
            ("faction", compact, 3 - side),
            ("client", client, side),
            ("off_by_one", compact + 1, side),
        ]:
            edits.append(
                (f"{name}_{key}", "catalog", original, f'("{name}", {race}, {faction})')
            )
        edits.append(
            (
                f"{name}_wire_client",
                "catalog",
                "check(race.into(), side.into(), wearer)",
                f"check(if race == {compact} {{ {client}. }} else {{ race.into() }}, side.into(), wearer)",
            )
        )
    run(
        [
            *edits,
            (
                "previous_stride",
                "catalog",
                "self.index() % RACES.len()",
                "self.index() % 18",
            ),
            (
                "crossed_90",
                "catalog",
                "        Self::DarkIronDwarf90,\n        Self::MagharOrc90,",
                "        Self::MagharOrc90,\n        Self::DarkIronDwarf90,",
            ),
            VISITS[0],
            ("wrap_cache_36", "intake", BIT, "1u64 << (wearer.index() % 36)"),
            ("last_alias", "intake", BIT, "1u64 << wearer.index().min(38)"),
        ]
    )
