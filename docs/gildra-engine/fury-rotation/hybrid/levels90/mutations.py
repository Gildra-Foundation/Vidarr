"""Directed mutations against the same Rust tests before and after each change."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
from mutate import mutate

cases = [
    ("only_81", "81 | 90", "81"),
    ("only_90", "81 | 90", "90"),
    ("allow_intermediate", "81 | 90", "81..=90"),
    ("allow_unknown", "!matches!(player_level, 81 | 90)", "false"),
    (
        "unchecked_90",
        "if item.is_pet()",
        "if player_level == 90 { return Ok(()); } if item.is_pet()",
    ),
    (
        "adjacent_90",
        "expected == level",
        "expected == level - i32::from(player_level == 90)",
    ),
    (
        "unverified_90",
        '_ => Err("level_disagreement")',
        '_ if player_level == 90 => Ok(()), _ => Err("level_disagreement")',
    ),
    ("pet_90", "item.is_pet()", "item.is_pet() && player_level != 90"),
    (
        "compatibility",
        "self.check_for(item, level, 81)",
        "self.check_for(item, 81, 81)",
    ),
]
mutate("levels", ("snapshot", "dbc", "levels"), cases, 4)
