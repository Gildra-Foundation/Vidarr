"""Mutate one Gnome stat or identity decision per copy of retail-formulas."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
import mutate_fury as m

stats = "fury/equipped.rs"
edits = [
    ("wrong_base", stats, "Gnome = 7", "Gnome = 8"),
    ("lose_haste", stats, "Racial::Gnome | Racial::Goblin", "Racial::Goblin"),
    ("alias_goblin", stats, '"gnome" => Racial::Gnome', '"gnome" => Racial::Goblin'),
    ("wrong_identity", "fury/profile.rs", '("gnome", 7)', '("gnome", 8)'),
]
m.SUITES["gnome"] = (
    ("fury::equipped::racial::", "fury::profile::independent::"),
    edits,
)
if __name__ == "__main__":
    raise SystemExit(m.main())
