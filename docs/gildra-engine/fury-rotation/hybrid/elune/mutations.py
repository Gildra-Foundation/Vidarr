"""Run in standalone/retail-formulas on the target revision."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
import mutate_fury as m

stats = "fury/equipped.rs"
inputs = "fury/profile.rs"
cache = "fury/rotation/hybrid/reuse.rs"
edits = [
    ("wrong_base", stats, "NightElf = 4", "NightElf = 5"),
    ("day_no_crit", stats, " || race == ELUNE_DAY", ""),
    ("night_no_haste", stats, " || race == ELUNE_NIGHT", ""),
    ("double_buff", stats, "race == ELUNE_DAY", "racial == Racial::NightElf"),
    (
        "night_as_day",
        inputs,
        'Some("night") => Some(ELUNE_NIGHT)',
        'Some("night") => Some(ELUNE_DAY)',
    ),
    (
        "unconditional_day",
        inputs,
        'Some("day") => Some(ELUNE_DAY)',
        "Some(_) => Some(ELUNE_DAY)",
    ),
    ("ignore_race", inputs, 'Some("night_elf") => match', 'Some("human") => match'),
    (
        "optional_time",
        inputs,
        'issues.push(Issue::Missing("time_of_day"));\n                None',
        "Some(ELUNE_NIGHT)",
    ),
    (
        "wrong_mask",
        inputs,
        'ELUNE_DAY | ELUNE_NIGHT => "night_elf"',
        'ELUNE_DAY => "night_elf"',
    ),
    (
        "shared_draws",
        cache,
        "elune_day: race == crate::fury::profile::ELUNE_DAY",
        "elune_day: false",
    ),
]
m.SUITES["elune"] = (
    (
        "fury::equipped::racial::",
        "fury::profile::independent::",
        "fury::rotation::hybrid::reuse::tests::",
    ),
    edits,
)
if __name__ == "__main__":
    raise SystemExit(m.main())
