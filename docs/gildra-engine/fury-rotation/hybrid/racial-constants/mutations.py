"""Recompile each production mutation behind the same Rust property tests."""

from pathlib import Path
import sys

sys.path.insert(
    0, str(Path(__file__).resolve().parents[5] / "standalone/retail-formulas")
)
import mutate_fury as m

src = "fury/equipped.rs"
scale = "0.25 * crate::market_set::item_scale(usize::from(self.level()))?"
edits = [
    ("draenei_scale90", scale, "0.25 * crate::market_set::item_scale(90)?"),
    ("draenei_floor", scale, f"({scale}).floor()"),
    ("draenei_no_bonus", scale, "0."),
    (
        "mastery_fraction",
        "mastery_points * mastery / 100.",
        "(8. + bonuses.mastery_points) * mastery / 100.",
    ),
    (
        "mastery_points",
        "mastery_points,\n            mastery:",
        "mastery_points: 8. + bonuses.mastery_points,\n            mastery:",
    ),
    (
        "awakened_one_side",
        "Racial::DracthyrAlliance | Racial::DracthyrHorde",
        "Racial::DracthyrHorde",
    ),
    ("no_brush", "Racial::Highmountain | Racial::KulTiran", "Racial::Highmountain"),
    (
        "neutral_alias",
        '"pandaren_horde" => Racial::PandarenHorde',
        '"pandaren_horde" => Racial::Pandaren',
    ),
    (
        "opposite_side",
        '"pandaren_alliance" => Racial::PandarenAlliance',
        '"pandaren_alliance" => Racial::PandarenHorde',
    ),
    ("new_default", "_ => return Err(Error::Entry),", "_ => Racial::Draenei,"),
]
m.SUITES["racial_constants"] = (
    ("fury::equipped::racial::",),
    [(name, src, old, new) for name, old, new in edits],
)
if __name__ == "__main__":
    raise SystemExit(m.main())
