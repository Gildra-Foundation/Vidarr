"""One change at a time in the loader or in the equipped-stat transition."""

import mutate_fury as m

CORE = "fury/profile.rs"
INPUT = "fury/profile/input.rs"
m.SUITES["profile_input"] = (
    ("fury::profile::input::tests::",),
    [
        ("opt_in", CORE, "self.parse(source, false)", "self.parse(source, true)"),
        ("lost_change", CORE, "pending.push((key, actual.to_owned()))", "()"),
        (
            "ignore_missing",
            INPUT,
            "verified(slot, &text).ok_or(Issue::Mismatch(slot))?",
            "match verified(slot,&text){Some(x)=>x,None=>continue}",
        ),
        (
            "main_to_off",
            INPUT,
            "gear.new_weapons[0] = Some(w)",
            "gear.new_weapons[1] = Some(w)",
        ),
        (
            "off_to_main",
            INPUT,
            "gear.new_weapons[1] = Some(w)",
            "gear.new_weapons[0] = Some(w)",
        ),
        ("omit_old_stats", INPUT, "- f64::from(old[j])", "+ 0."),
        ("wrong_armor", INPUT, "stats.armor += delta(1)", "stats.armor += delta(2)"),
        ("keep_bonus", INPUT, "stats.bonus_armor -= f64::from(old[6]);", ""),
        ("shift_rating", INPUT, "delta(j + 2)", "delta(j + 1)"),
        ("stale_slot", INPUT, "gear.allocations[i] = Some([s, a, c, h, m, v, 0]);", ""),
        ("stale_weapon", CORE, "self.gear.new_weapons[i]", "self.gear.new_weapons[1-i]"),
        ("runes", INPUT, "self.actor.excluded_omnium()", "&[]"),
    ],
)
if __name__ == "__main__":
    raise SystemExit(m.main())
