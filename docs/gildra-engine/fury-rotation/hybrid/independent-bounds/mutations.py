"""One source edit per Rust build, with clean controls on both sides."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
from mutate import mutate

cases = [
    ("legacy_only", "let distinct = Wearer::SUPPORTED", "let distinct = Wearer::ALL"),
    ("borrow_first", "wearer.index()", "0"),
    ("omit_extra_81", "81 => 3,", "81 => 0,"),
    ("omit_extra_90", "90 => 4,", "90 => 2,"),
    ("all_high", "81 => 3,", "81 => 4,"),
    ("all_low", "90 => 4,", "90 => 3,"),
    ("skip_unpinned", "if changed || !Wearer::ALL.contains(&wearer)", "if changed"),
    ("skip_baseline", "sums + offers + 1", "sums + offers"),
    ("truncate_single", "sums + offers + 1", "sums + 1"),
    (
        "ignore_flags",
        "sum_cap(wearer, offers, sums, modified)",
        "sum_cap(wearer, offers, sums, false)",
    ),
    (
        "race_instead_of_level",
        "if wearer.level() == 81",
        "if wearer == Wearer::BloodElf81",
    ),
    ("wrong_81_offers", "(274, 4154)", "(272, 4154)"),
    ("wrong_90_pairs", "( 88,  704)", "( 88,  614)"),
    ("wrong_90_offers", "( 88,  704)", "( 85,  704)"),
    (
        "ignore_level_cache",
        "extra_levels * rows.next_power_of_two()",
        "0 * rows.next_power_of_two()",
    ),
    ("only_first_view", "for &w in &distinct", "for &w in &distinct[..1]"),
]
mutate(
    "reservations",
    ["snapshot", "catalog", "dbc", "levels", "intake", "prepared", "reservations"],
    cases,
    11,
    "raw_caps",
)
