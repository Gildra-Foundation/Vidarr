"""Use the shared isolated runner from standalone/retail-market."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from mutate import mutate

cases = [
    ("digest", "!= digest", "== digest"),
    ("size", "text.len() != bytes", "false"),
    ("gzip", "bytes as u64 + 1", "bytes as u64"),
    ("level", "player_level: 81", "player_level: 90"),
    ("bonus", "bonuses: &item.bonus_lists", "bonuses: &[]"),
    ("drop", "level.drop_level = value", "level.drop_level = 0"),
    ("tuning", "level.tuning = value", "level.tuning = 0"),
    ("redirect", "stats.redirect = value", "stats.redirect = 0"),
    ("craft", "m.kind - 29", "30 - m.kind"),
    ("duplicate", "seen & bit != 0", "false"),
    ("modifier_range", "38..=51", "38..=52"),
    ("provenance", "0..=10_000_000", "0..10_000_000"),
    ("context", "0..=10_000)", "0..=10_001)"),
    ("pets", "item.is_pet()", "false"),
    ("count", "item.bonus_lists.len() > 20", "false"),
]
mutate("dbc", ["snapshot", "dbc"], cases, 4)
