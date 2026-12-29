"""One isolated edit per CLI build, run against real input files."""

from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
run = runpy.run_path(str(HERE.parent / "equipped-cli/mutations.py"))["run"]

EDITS = [
    ("factor", ".checked_mul(4)", ".checked_mul(3)"),
    ("skip", "let refined = check.unresolved();", "let refined = false;"),
    ("all", "let refined = check.unresolved();", "let refined = true;"),
    ("share", "grants[i] = share;", "grants[i] = 0;"),
    ("bypass", "== SCREENS {", "== 1 {"),
    ("candidates", '"candidates":unique,', '"candidates":before,'),
    ("charge", '"reserved_bytes":charges[slot]', '"reserved_bytes":0'),
    ("cross_profile", "let actor = i % profiles;", "let actor = 0;"),
    ("report", '"refinement_batches":refinement_batches,', '"refinement_batches":[],'),
    (
        "lose_pending",
        "Ok(Outcome::Pending(m, check))",
        "Ok(Outcome::Done(summary(m,&check,false)))",
    ),
]

if __name__ == "__main__":
    run("tests/market.rs", EDITS, 3)
