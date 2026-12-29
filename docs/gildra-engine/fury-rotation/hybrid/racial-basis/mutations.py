"""Compile individual changes and demand a failing Rust assertion, including ID checks."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
import mutate_fury as m

file = "fury/racial.rs"
edits = [
    ("wrong_ap", "1.286279 * scale", "1.256279 * scale"),
    ("nearest", "scale + 0.001).trunc()", "scale + 0.001).round()"),
    ("double", "1.286279 * scale", "2.572558 * scale"),
    ("lost_power", "stats.strength * self.power_factor()", "stats.strength"),
    ("drop_stacks", "full_plate, stacks)?", "full_plate, 0)?"),
    ("permanent", "if active {", "if true {"),
    ("never", "if active {", "if false {"),
    (
        "interval",
        "stats.attack_haste /= TROLL_HASTE",
        "stats.attack_haste *= TROLL_HASTE",
    ),
    ("troll_cd", "Self::Berserking => 180_000", "Self::Berserking => 120_000"),
    ("orc_duration", "Self::BloodFury => 15_000", "Self::BloodFury => 12_000"),
]
m.SUITES["racial_basis"] = (
    ("fury::racial::", "fury::equipped::racial::generated_racial"),
    [(name, file, a, b) for name, a, b in edits]
    + [
        ("orc_id", "fury/equipped.rs", "Orc = 2,", "Orc = 5,"),
        ("troll_id", "fury/equipped.rs", "Troll = 8,", "Troll = 12,"),
    ],
)
if __name__ == "__main__":
    raise SystemExit(m.main())
