"""Directional changes to the physical-variant cache and admission rules."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from mutate import mutate

cases = [
    ("fixed_cap", "required > player_level", "required > 81"),
    ("ignore_requirement", "b.scaling.required > player_level", "false"),
    ("exclude_equal", "required > player_level", "required >= player_level"),
    ("wrong_actor", "db.resolve_for(item, player_level)", "db.resolve_for(item, 81)"),
    ("always_count", "if c.seen & bit == 0", "if true"),
    ("share_count", "let bit = 1 << wearer.index()", "let bit = 1"),
    ("forget_first", "c.seen |= bit", "c.seen = bit"),
    ("no_cache", "Some(c) => c,", "Some(c) => {c.result = resolve(); c},"),
    ("omit_failures", "if c.seen & bit == 0", "if c.result.is_ok() && c.seen & bit == 0"),
]
mutate("intake", ["snapshot", "catalog", "dbc", "levels", "intake"], cases, 4, "raw_")
