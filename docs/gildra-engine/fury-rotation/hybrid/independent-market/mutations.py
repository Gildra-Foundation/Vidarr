"""Compile modified CLI binaries and exercise the real independent input path."""

from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
tools = runpy.run_path(str(HERE.parent / "equipped-cli/mutations.py"))
EDITS = [
    ("control_only", "independent: r.independent,", "independent: false,"),
    ("lose_control", "independent: r.independent,", "independent: true,"),
    ("plate_off", "json!(candidate.full_plate)", "json!(false)"),
    (
        "hands_reversed",
        "candidate.weapons.map(|w| [w.min, w.max, w.speed, w.dps])",
        "candidate.weapons.into_iter().rev().map(|w| [w.min, w.max, w.speed, w.dps]).collect::<Vec<_>>()",
    ),
    ("use_average", "[w.min, w.max, w.speed, w.dps]", "[w.max, w.max, w.speed, w.dps]"),
    ("invert_slots", "!input.sources.iter().any", "input.sources.iter().any"),
    ("blood_elf_is_control", "!self.independent && self.wearer", "self.wearer"),
    ("scope_first", "a.scope() == actors[0].scope()", "a.wearer == actors[0].wearer"),
    *[
        edit
        for edit in tools["EDITS"]
        if edit[0] in ("consume", "shift_hash", "wrong_actor", "stock_or_copy")
    ],
]

if __name__ == "__main__":
    tools["run"]("tests/independent.rs", EDITS, 4)
