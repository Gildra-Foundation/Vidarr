"""Run from standalone/retail-market."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from mutate import mutate

cases = [
    ("pin", 'source != format!("{pins:x}")', "false"),
    ("duplicate", "key() >=", "key() >"),
    ("pet", "item.is_pet()", "false"),
    ("context", "item.id, item.context,", "item.id, context,"),
    ("bonus", "item.bonus_lists.as_slice()", "bonuses"),
    ("modifier", "mods.iter()", "mods.iter().take(0)"),
    ("level", "expected == level", "expected <= level"),
    ("dispute", '_ => Err("level_disagreement")', "_ => Ok(())"),
]
mutate("levels", ("snapshot", "dbc", "levels"), cases, 4)
