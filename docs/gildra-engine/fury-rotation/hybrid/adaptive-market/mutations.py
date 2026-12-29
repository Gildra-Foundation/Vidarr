"""Compile the CLI against the real market library for each changed decision."""

from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
EDITS = [
    (
        "prefix_only",
        ".skip(1)\n        .filter_map",
        ".skip(1).take(1)\n        .filter_map",
    ),
    ("include_self", ".skip(1)\n        .filter_map", ".skip(0)\n        .filter_map"),
    (
        "ignored_depth",
        "self.pending.push((check, next));",
        "self.pending.push((check, 32));",
    ),
    ("unrecorded", 'report["contrasts"]["next_groups"] = json!(next);', ""),
    (
        "false_resolution",
        "summary(m, &check, true, unresolved)",
        "summary(m, &check, true, false)",
    ),
    ("all_long", '"vector_groups":work', '"vector_groups":unique * 32'),
    (
        "mislabel",
        'save(&path, "refined.json", &report)?;',
        'save(&path, "final.json", &report)?;',
    ),
]

if __name__ == "__main__":
    runpy.run_path(str(HERE.parent / "equipped-cli/mutations.py"))["run"](
        "tests/precision.rs", EDITS, 1
    )
