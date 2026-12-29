"""Compile independent mutations in a temporary Rust source tree."""

from functools import partial
from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
import mutate_fury as m

stats = "fury/equipped.rs"
hits = "fury/thunder.rs"
m.SUITES["affinity"] = (
    (
        "fury::equipped::racial::nightborne",
        "fury::equipped::racial::generated_racial_properties",
    ),
    [
        (
            "other_race",
            stats,
            "racial == Racial::Nightborne",
            "racial == Racial::Worgen",
        ),
        ("wrong_base", stats, "Nightborne = 27", "Nightborne = 29"),
        ("clap", hits, "matches!(id, BOLT | BLAST)", "true"),
        ("no_blast", hits, "BOLT | BLAST", "BOLT"),
        ("no_bolt", hits, "BOLT | BLAST", "BLAST"),
        ("stack", hits, "factor *= 1.01;", "factor *= 1.01 * 1.01;"),
        ("additive", hits, "factor *= 1.01;", "factor += 0.01;"),
        (
            "feedback",
            hits,
            "chance: chance.min(1.),",
            "chance: (chance * if terms.magical_affinity {1.01} else {1.}).min(1.),",
        ),
    ],
)
if __name__ == "__main__":
    for _, file, old, new in m.SUITES["affinity"][1]:
        m.replace(Path(file).read_text(), old, new)
    m.cargo_test = partial(m.cargo_test, timeout=600)
    raise SystemExit(m.main())
