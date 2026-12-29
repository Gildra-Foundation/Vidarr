"""Integration mutants around the partitioner and the scheduler."""

from pathlib import Path
import runpy

EDITS = [
    ("omit_actor", "for actor in 0..profiles {", "for actor in 1..profiles {"),
    ("mix", ".step_by(profiles)", ".step_by(1)"),
    ("missing_last", "in &ids[block]", "in &ids[block.start..block.end-1]"),
    ("reverse", "in &ids[block]", "in ids[block].iter().rev()"),
    ("wrong_limit", "partition(&keys, ALTERNATIVES)", "partition(&keys, 5)"),
    (
        "reserve_min",
        ".map(|&(i, _)| memory.request_bytes[i])\n                    .max()",
        ".map(|&(i, _)| memory.request_bytes[i])\n                    .min()",
    ),
    (
        "wrong_order",
        "sort_unstable_by_key(|batch| batch.rows[0].0)",
        "sort_unstable_by_key(|batch| std::cmp::Reverse(batch.rows[0].0))",
    ),
    (
        "drop_sparse",
        "(Round::Refine(_), Outcome::Pending(_, check)) => check.plate_keys(),",
        "(Round::Refine(_), Outcome::Pending(_, _)) => continue,",
    ),
]

if __name__ == "__main__":
    path = Path(__file__).resolve().parent.parent / "equipped-cli/mutations.py"
    runpy.run_path(str(path))["run"]("tests/reuse.rs", EDITS, 2)
