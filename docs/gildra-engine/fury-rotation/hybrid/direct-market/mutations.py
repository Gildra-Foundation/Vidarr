"""One real CLI per edit, always rebuilding from the same source."""

from pathlib import Path
import runpy

EDITS = [
    ("leader_id", "m.id(g.leader)", "usize::MAX"),
    ("reverse_gap", '"delta_dps":g.delta_dps', '"delta_dps":-g.delta_dps'),
    ("missing_edge", "rows.len()*(rows.len()-1)/2", "rows.len()-1"),
    ("narrow", "DIRECT_WIDTH: f64 = 3.2", "DIRECT_WIDTH: f64 = 2.0"),
    ("invert", "check.directly_close(", "!check.directly_close("),
    (
        "mask",
        '"unresolved":unresolved,\n        "fixed_reference',
        '"unresolved":!unresolved,\n        "fixed_reference',
    ),
    ("hide_reference", '"fixed_reference_unresolved"', '"unused"'),
    ("hide_error", '"se_dps":g.standard_error', '"se_dps":1.0'),
]

if __name__ == "__main__":
    path = Path(__file__).resolve().parent.parent / "equipped-cli/mutations.py"
    runpy.run_path(str(path))["run"]("tests/market.rs", EDITS, 3)
