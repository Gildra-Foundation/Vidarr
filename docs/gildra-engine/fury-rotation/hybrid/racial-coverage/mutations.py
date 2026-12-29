"""One production source replacement per compilation with clean controls."""

import mutate_fury as m

src = "fury/equipped.rs"

edits = [
    ("fallback", "_ => return Err(Error::Entry),", "_ => Racial::Human,"),
    ("cache_collision", "Ok(self.racial(race)? as u8)", "Ok(1)"),
    ("worgen_id", "Worgen = 22", "Worgen = 21"),
    ("no_viciousness", "Racial::BloodElf | Racial::Worgen", "Racial::BloodElf"),
    ("no_brawn", "CriticalDamage::mountain()", "CriticalDamage::default()"),
    ("human_90", "ratings.human_at(scale)?", "ratings.human()?"),
    (
        "no_mountaineer",
        "bonuses.damage_versatility + vers",
        "bonuses.damage_versatility",
    ),
    (
        "mountaineer_mult",
        "bonuses.damage_versatility + vers",
        "bonuses.damage_versatility * (1. + vers)",
    ),
    ("no_haste", "{ 1.01 }", "{ 1. }"),
    ("haste_additive", " * haste)", " + (haste - 1.))"),
    ("wrong_base", "72, racial as u8", "72, 1"),
]
m.SUITES["race64"] = (
    ("fury::equipped::racial::",),
    [(name, src, old, new) for name, old, new in edits],
)
if __name__ == "__main__":
    raise SystemExit(m.main())
