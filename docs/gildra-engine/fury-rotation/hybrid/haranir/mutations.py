"""Audit both Haranir factions with compiled Rust mutations."""

from functools import partial
from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
import mutate_fury as m

stats = "fury/equipped.rs"
m.SUITES["lash_out"] = (
    (
        "fury::equipped::racial::haranir",
        "fury::equipped::racial::generated_racial_properties",
        "fury::profile::independent::haranir",
    ),
    [
        ("neutral", "critical.rs", "Self(1.01)", "Self(1.0)"),
        ("mountain", stats, "CriticalDamage::lash_out()", "CriticalDamage::mountain()"),
        (
            "wrong_faction",
            stats,
            '"haranir_horde" => Racial::HaranirHorde',
            '"haranir_horde" => Racial::HaranirAlliance',
        ),
        (
            "crit_chance",
            stats,
            "Racial::BloodElf | Racial::Worgen",
            "Racial::BloodElf | Racial::Worgen | Racial::HaranirAlliance",
        ),
        (
            "target_override",
            "fury/profile.rs",
            'check("source", "default", false);',
            'check("source", "default", false); fields.remove("target_race");',
        ),
        ("crit_bonus", "critical.rs", "2. * self.0 - 1.", "self.0"),
    ],
)
if __name__ == "__main__":
    for _, file, old, new in m.SUITES["lash_out"][1]:
        m.replace(Path(file).read_text(), old, new)
    m.cargo_test = partial(m.cargo_test, timeout=600)
    raise SystemExit(m.main())
