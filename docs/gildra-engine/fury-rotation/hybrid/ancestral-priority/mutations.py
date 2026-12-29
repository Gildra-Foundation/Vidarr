"""Inject one defect per build in a temporary crate. Count only test failures."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
import mutate_fury as m

file = "fury/static_priority.rs"
enrage = "fury/static_priority/enrage.rs"
race = "fury/racial.rs"
call = "score(&active, &direct, &hits, thorim)?"
edits = [
    ("duration", file, "as f64 / 120_000.", "as f64 / 100_000."),
    ("fireblood_ms", race, "Self::Fireblood => 8_000,", "Self::Fireblood => 15_000,"),
    ("first_only", file, "1..=outcomes", "1..=1"),
    ("repeat_first", file, "full_plate, 0, slot)?", "full_plate, 0, 1)?"),
    ("sum_bonuses", file, "value / outcomes as f64", "value"),
    (
        "haste_ignored",
        file,
        "score(&active, &strikes, &rampage, thorim)?\n                }",
        "score(&stats, &strikes, &rampage, thorim)?\n                }",
    ),
    ("stale_clock", enrage, "if cycle == prior", "if true"),
    (
        "stale_crit",
        enrage,
        "if cycle == prior",
        "if cycle == (EnrageCycle { bt_crit: cycle.bt_crit, ..prior })",
    ),
    (
        "boosted_strength_floor",
        file,
        "terms(&active, raw)?",
        "terms(&active, active.strength)?",
    ),
    (
        "ignore_second_failure",
        file,
        call + "\n                }\n                RacialAction::None",
        call[:-1]
        + ".unwrap_or(normal)\n                }\n                RacialAction::None",
    ),
]
for key, old, new in [
    ("white", "&active", "&stats"),
    ("strikes", "&direct", "&strikes"),
    ("rampage", "&hits", "&rampage"),
]:
    prefix = "terms(&active, raw)?;\n                    "
    edits.append(("base_" + key, file, prefix + call, prefix + call.replace(old, new)))

m.SUITES["ancestral_priority"] = (("fury::static_priority::windows::",), edits)

if __name__ == "__main__":
    raise SystemExit(m.main())
