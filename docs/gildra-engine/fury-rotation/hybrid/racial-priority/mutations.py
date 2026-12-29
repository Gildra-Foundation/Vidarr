"""Apply individual priority defects in a disposable copy using the shared runner."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
import mutate_fury as m

source = "fury/static_priority.rs"
orc = "score(&active, &direct, &hits, thorim)?"
troll = "score(&fast, &strikes, &rampage, thorim)?"
edits = [
    ("wrong_horizon", source, "as f64 / 120_000.", "as f64 / 150_000."),
    ("no_orc", source, orc, "normal"),
    ("base_spells", source, orc, orc.replace("&direct", "&strikes")),
    ("base_white", source, orc, orc.replace("&active", "&stats")),
    ("base_hits", source, orc, orc.replace("&hits", "&rampage")),
    ("skip_stack", source, "if self.entry(137004).is_some()", "if false"),
    (
        "early_stack",
        source,
        "hits.damage[1..].copy_from_slice(&later.damage[1..]);",
        "hits.damage = later.damage;",
    ),
    ("no_reck_gate", source, "if self.entry(112281).is_none()", "if false"),
    ("no_troll", source, troll, troll.replace("&fast", "&stats")),
    ("ignore_error", source, troll, troll[:-1] + ".unwrap_or(normal)"),
    ("stale_clock", "fury/static_priority/enrage.rs", "if cycle == prior", "if true"),
]
m.SUITES["racial_priority"] = (("fury::static_priority::windows::",), edits)

if __name__ == "__main__":
    raise SystemExit(m.main())
