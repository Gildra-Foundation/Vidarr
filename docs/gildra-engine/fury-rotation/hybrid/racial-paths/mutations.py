"""One real source replacement per compilation, plus clean controls."""

import mutate_fury as m

ordinary = "crate::critical::CriticalDamage::default()"
policy = "self.racial_critical(race)?"
src = "fury/equipped.rs"

edits = [
    ("lost_acuity", src, "if id == 10 { 0.01 }", "if id == 10 { 0. }"),
    (
        "all_mountain",
        src,
        "1 | 10 | 24 => Ok(CriticalDamage::default())",
        "1 | 10 | 24 => Ok(CriticalDamage::mountain())",
    ),
    ("wrong_strength", src, '(90, "dwarf") => Ok(3)', '(90, "dwarf") => Ok(24)'),
    ("crit_excess", "critical.rs", "2. * self.0 - 1.", "self.0"),
    (
        "unknown_strike",
        "fury/analytical.rs",
        policy,
        "self.racial_critical(race).unwrap_or_default()",
    ),
    (
        "slayer",
        "fury/rotation/hybrid/horizon/slayer.rs",
        "b.racial_critical(c.race)?",
        ordinary,
    ),
    (
        "model_factory",
        "fury/rotation.rs",
        policy + ";\n        Ok(move",
        ordinary + ";\n        Ok(move",
    ),
    (
        "conductivity",
        "fury/thunder.rs",
        "let mut bonus = terms.crit_bonus;",
        "let mut bonus = 1.;",
    ),
    next(v for v in m.MUTATIONS if v[0] == "race_crit"),
]
for name in "analytical charge auto_attacks bloodbath storm_bolt odyn".split():
    edits.append((name, f"fury/{name}.rs", policy, ordinary))
m.SUITES["racial"] = (
    ("fury::equipped::racial::", "fury::static_priority::tests::"),
    edits,
)
if __name__ == "__main__":
    raise SystemExit(m.main())
