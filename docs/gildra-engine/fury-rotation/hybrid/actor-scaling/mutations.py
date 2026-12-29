"""Compile each change against the complete market DBC suite."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from mutate import mutate

cases = [
    ("default", "self.resolve_for(item, 81)", "self.resolve_for(item, 90)"),
    ("legacy_inputs", "inputs_for(item, 81)", "inputs_for(item, 90)"),
    ("ignore_level", "inputs_for(item, player_level)?", "inputs_for(item, 81)?"),
    ("fixed_level", "player_level: i32::from(player_level)", "player_level: 90"),
    ("admit_zero", "1..=90).contains(&player_level)", "0..=90).contains(&player_level)"),
    ("drop_max", "1..=90).contains(&player_level)", "1..90).contains(&player_level)"),
    ("admit_91", "1..=90).contains(&player_level)", "1..=91).contains(&player_level)"),
    ("drop", "level.drop_level = value", "level.drop_level = i32::from(player_level)"),
    ("supply_drop", "drop_level: 0", "drop_level: 90"),
]
mutate("dbc", ["snapshot", "dbc"], cases, 5)
