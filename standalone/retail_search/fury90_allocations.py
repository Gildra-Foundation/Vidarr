"""M82 static Slayer adapter. None requires a fresh native probe."""

from pathlib import Path
from .fury_allocations import allocation_rows, decode
from .fury90_market import changes


def resolve(root: Path, folder: Path, exe: Path) -> list[dict | None]:
    """One result per fury90_market.changes(folder), without reading probes."""
    variants = changes(folder)
    rows = allocation_rows(root, exe, variants, "slayer", 90)
    return [
        decode(line, i, change, "slayer")
        for i, (line, change) in enumerate(zip(rows, variants, strict=True))
    ]
