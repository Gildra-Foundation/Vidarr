"""One real Rust build per changed bound, plus both original controls."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
from mutate import mutate

cases = [
    ("only_pairs", "sums + offers + 1", "sums"),
    ("lose_baseline", "sums + offers + 1", "sums + offers"),
    ("lose_singles", "sums + offers + 1", "sums + 1"),
    ("inflate_fixed", "if changed {", "if true {"),
    ("fixed_output", "sum_cap(offers, sums, changed)", "sums"),
    ("fixed_control", "sum_cap(offers, sums, modified)", "sums"),
    ("first_actor", "flags[i % wearers.len()]", "flags[0]"),
    ("extra_flags", "changed.len() != wearers.len()", "changed.len() < wearers.len()"),
    (
        "missing_flags",
        "changed.len() != wearers.len()",
        "changed.len() > wearers.len()",
    ),
    (
        "unknown_source",
        "shape(name, realm, Wearer::BloodElf81)",
        "shape(name, realm, Wearer::BloodElf81).or(Some((1,1,1,1)))",
    ),
    ("drop_catalog", "CATALOG + SCRATCH.max(", "SCRATCH.max("),
    ("wrong_realm_space", "archive_bytes(rows, raw));", "archive_bytes(1, raw));"),
    (
        "strict_source",
        "source_bytes > self.limit_bytes",
        "source_bytes >= self.limit_bytes",
    ),
    (
        "load_concurrently",
        "self.limit_bytes - self.source_shared_bytes",
        "self.limit_bytes - self.shared_bytes",
    ),
    (
        "free_profiles",
        "source_shared_bytes = shared_bytes",
        "source_shared_bytes = TABLES + workers * WORKER",
    ),
]
mutate(
    "reservations",
    ["snapshot", "catalog", "dbc", "levels", "intake", "prepared", "reservations"],
    cases,
    9,
    "raw_caps",
)
