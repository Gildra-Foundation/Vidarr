"""One source change per executable, on a private copy of retail-formulas."""

import mutate_fury as m

CORE = "fury/profile.rs"
INPUT = "fury/profile/input.rs"
m.SUITES["independent"] = (
    ("fury::profile::",),
    [
        *[
            (
                f"copy_{slot}",
                CORE,
                f"Hand::Borrowed(weapon({i})?)",
                f"{{ let w = weapon({i})?; Hand::Owned(Weapon {{ min: w.min, max: w.max, speed: w.speed, dps: w.dps }}) }}",
            )
            for slot, i in [("main_hand", 14), ("off_hand", 15)]
        ],
        ("impersonate_control", CORE, "Control::named(name).is_some()", "false"),
        ("wrong_mask", CORE, '("goblin", 9)', '("goblin", 8)'),
        ("race_fallback", CORE, "race_record(text).map", 'race_record("human").map'),
        ("level_fallback", CORE, 'Some("81") => Some(81)', 'Some("81") => Some(90)'),
        ("empty_plate", CORE, '"neck" | "back"', '"head" | "neck" | "back"'),
        ("empty_weapon", CORE, '"neck" | "back"', '"off_hand" | "neck" | "back"'),
        ("empty_trinket", CORE, ' | "trinket2"', ""),
        ("unverified", CORE, "pending.push((key, actual.to_owned()))", "()"),
        (
            "approve_missing",
            INPUT,
            "verified(slot, &text).ok_or(Issue::Mismatch(slot))?",
            "match verified(slot,&text){Some(x)=>x,None=>continue}",
        ),
        (
            "main_to_off",
            INPUT,
            "hands[0] = Some(Hand::Owned(w))",
            "hands[1] = Some(Hand::Owned(w))",
        ),
        (
            "off_to_main",
            INPUT,
            "hands[1] = Some(Hand::Owned(w))",
            "hands[0] = Some(Hand::Owned(w))",
        ),
        (
            "residual",
            INPUT,
            "ItemStats::default()",
            "ItemStats { strength:1., ..ItemStats::default() }",
        ),
        ("armor", INPUT, "stats.armor += delta(1)", "stats.armor += delta(2)"),
        ("rating", INPUT, "delta(j + 2)", "delta(j + 1)"),
        ("bonus", INPUT, "stats.bonus_armor -= f64::from(old[6]);", ""),
        ("stale", INPUT, "allocations[i] = Some([s, a, c, h, m, v, 0]);", ""),
        ("neck_plate", INPUT, '"head"', '"neck"'),
        ("hidden_runes", INPUT, "&self.character.omnium", "&[]"),
    ],
)

if __name__ == "__main__":
    raise SystemExit(m.main())
