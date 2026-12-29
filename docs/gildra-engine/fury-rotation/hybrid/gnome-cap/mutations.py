"""One source edit at a time in a throwaway copy of the complete Rust library."""

from pathlib import Path
import sys

sys.path.insert(
    0, str(Path(__file__).resolve().parents[5] / "standalone/retail-formulas")
)
import mutate_fury as m

edits = [
    ("wrong_id", "if id == 7", "if id == 9"),
    ("all_races", "if id == 7", "if true"),
    ("no_floor", "(self.cap.points() * 1.05).floor()", "self.cap.points() * 1.05"),
    (
        "round_instead",
        "(self.cap.points() * 1.05).floor()",
        "(self.cap.points() * 1.05).round()",
    ),
    ("flat_five", "self.cap.points() * 1.05", "self.cap.points() + 5."),
    ("amplify_gains", "if id == 7 {", "if id == 7 { self.generator_factor *= 1.05;"),
    ("reject_cap", "current > self.cap", "current >= self.cap"),
    ("refund_first", "self.cap.0 - after_cost", "self.cap.0 - current.0"),
    ("ignore_unknown", "self.race_id(race)?", "self.race_id(race).unwrap_or(1)"),
]
m.SUITES["gnome_cap"] = (
    ("fury::rage::",),
    [(label, "fury/rage.rs", a, b) for label, a, b in edits],
)
if __name__ == "__main__":
    raise SystemExit(m.main())
