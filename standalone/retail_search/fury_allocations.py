"""Resolve bare Fury auction items from the M69 DBC tables, in raw input order.

Only return the static fields used by the auction selector and combat adapter.
None requires a fresh native probe. This module never opens an item answer file.
"""

from io import StringIO
from math import isfinite
from pathlib import Path
import subprocess

from .market_allocations import emit
from .market_effects import digest

# Full generated 12.1.0.69587 tables, independent of the auction snapshots.
TABLES = {
    "m54/levels3.db": "628fdaf71f827f141767a1c7dea220cce225b0cbbff975891a138caa4adb99e0",
    "m54/weapons.db": "76ded7e3317e622bbebe61ac43982f7e26e0848623db577c6c7eac74c9e95b23",
    "m55/stats.db": "4bf6827cbe773ac07d488d09b7e5fa86c29c91a87c8bb9f777e030a7d607d096",
    "m56/gear.db": "37245b4155a4f6f94833f688d5cae76dae2c845fc002b4a8e924da4f279bb80b",
}
# Inverse of the M82 native indices in fury90_market_join.compatible.
COLORS = {0: 0, 1: 1, 32: 6, 14: 7, 1 << 24: 24}


def decode(line, index, change, actor):
    """Read the market_allocations --gear wire format. Never infer effects."""
    row = line.split()
    if row[:3] != ["72", actor, str(index)] or len(row) < 5:
        raise ValueError("unexpected allocation response order")
    if row[3] == "fallback":
        return None
    if row[3] != "stats" or len(row) < 66:
        raise ValueError("invalid allocation record")
    level, required, quality, cls, sub, inv, socket = map(int, row[4:11])
    stats = list(map(int, row[11:57]))
    pos = 62 if cls == 2 else 57
    if row[pos] != "gear" or len(row) < pos + 9:
        raise ValueError("missing equipment constraints")
    if len(row) > pos + 9:
        # Even a complete spell tuple is not proof of the native item handlers.
        return None
    unique, set_id, profession, rank, *masks, count = map(int, row[pos + 1 :])
    if unique not in (0, 1) or count != sum(bool(m) for m in masks):
        raise ValueError("invalid equipment constraints")
    if (
        cls not in (2, 4)
        or not 1 <= level <= 1000
        or not 0 <= required <= 90
        or any(m not in COLORS for m in masks)
    ):
        return None
    item = dict(
        id=change["itemId"],
        gildra_metadata_version=2,
        ilevel=level,
        required_level=required,
        quality=quality,
        item_class=cls,
        item_subclass=sub,
        inventory_type=inv,
        socket_bonus_id=socket,
        socket_colors=[COLORS[m] for m in masks],
        unique_equipped=bool(unique),
        set_id=set_id,
        required_profession_id=profession,
        required_profession_rank=rank,
        # LevelTables and AllocationTables reject unknown tuning, bonuses and
        # redirects before emitting stats. The caller still checks equip rules.
        unknown_bonus_count=0,
        content_tuning_known=True,
        redirected_stats_known=True,
        gildra_no_item_effects=True,
        gildra_applied_stats_v1=stats,
    )
    if cls == 2:
        low, high, speed, tooltip, combat = map(float, row[57:62])
        if (
            not all(map(isfinite, (low, high, speed, tooltip, combat)))
            or low < 0
            or low > high
            or min(high, speed, tooltip, combat) <= 0
        ):
            # SimC omits gildra_weapon for rounded 0–0 damage.
            return None
        item["gildra_weapon"] = dict(
            minDamage=low,
            maxDamage=high,
            speedSeconds=speed,
            dps=combat,
        )
    return item


def allocation_rows(
    root: Path, exe: Path, variants: list[dict], actor: str, level: int
):
    """Keep the original ordered rows available for separate native audits."""
    if not 1 <= level <= 90 or actor.split() != [actor]:
        raise ValueError("invalid actor")

    paths = []
    for name, expected in TABLES.items():
        path = root / name
        if digest(path) != expected:
            raise ValueError(f"unverified allocation table {name}")
        paths.append(path)
    requests = StringIO()
    for i, change in enumerate(variants):
        # The request index retains physical identity including context and
        # modifier order. emit preserves bonus order and encodes scaling fields.
        emit(requests, actor, 72, dict(key=i, change=change))
    flags = [] if level == 90 else ["--player-level", str(level)]
    result = subprocess.run(
        [exe, *flags, *paths[:3], "--gear", paths[3]],
        input=requests.getvalue(),
        stdout=subprocess.PIPE,
        text=True,
        timeout=120,
        check=True,
    )
    rows = result.stdout.splitlines()
    if len(rows) != len(variants):
        raise ValueError("incomplete allocation responses")
    return rows
