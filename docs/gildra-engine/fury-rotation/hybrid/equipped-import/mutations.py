"""Compile independent loader changes against the same physical auction tests."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
from mutate import mutate

cases = [
    ("accept_suffix", 'format!("variant/{name}/{realm}/{lot}") != text', "false"),
    ("zero_lot", "|| lot == 0", ""),
    ("implicit_omnium", "&& !exclude_omnium", "&& false"),
    ("changed_flag", "!self.keys.is_empty()", "false"),
    ("drop_stats", "stats: self.plain.stats", "stats: [0; 6]"),
    (
        "tooltip",
        "                dps,",
        "                dps: (min + max) as f64 / (2. * speed),",
    ),
    ("wrong_slot", "rule.slots & (1 << bit) == 0", "false"),
    ("wrong_level", "conversion, wearer.level()", "conversion, 90"),
    (
        "same_profile",
        "let wearer = requests[i].wearer;",
        "let wearer = requests[0].wearer;",
    ),
    ("lost_provenance", "digest: receipt.digest.clone()", "digest: String::new()"),
    ("duplicate_stock", "!seen.insert", "false && !seen.insert"),
]
mutate(
    "equipment",
    ["snapshot", "catalog", "dbc", "levels", "intake", "prepared", "reservations", "equipment"],
    cases,
    3,
)
