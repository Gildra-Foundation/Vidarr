"""Test mixed profile limits in temporary Rust builds."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
from mutate import mutate

cases = [
    ("profile_limit", "count > limit_bytes / PROFILE", "count >= limit_bytes / PROFILE"),
    ("partial_market", "!jobs.len().is_multiple_of(wearers.len())", "false"),
    ("order", "key != &block[0]", "false"),
    ("always_first", "wearers[i % wearers.len()]", "wearers[0]"),
    ("only_first_view", "for &w in &distinct", "for &w in &distinct[..1]"),
    ("fixed_limits", "r.4[wearer.index()]", "r.4[0]"),
    ("no_extra", "extra_levels * rows.next_power_of_two()", "0 * rows.next_power_of_two()"),
    ("extra_per_actor", "extra_levels * rows.next_power_of_two()", "(profiles - 1) * rows.next_power_of_two()"),
    ("wrong_sums", "(343, 5740)", "(343, 5730)"),
    ("wrong_offers", "(341, 5730)", "(340, 5730)"),
]
mutate(
    "reservations",
    ["snapshot", "catalog", "dbc", "levels", "intake", "prepared", "reservations"],
    cases, 5, "raw_caps",
)
