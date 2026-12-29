"""Compile one plate or profile mutation at a time in a throwaway copy."""

import mutate_fury as m

PROFILE = "fury/profile.rs"
PLATE = "fury/plate.rs"
CHANGES = [
    ("accept_duplicate", PROFILE, "if names.next().is_some()", "if false"),
    ("accept_prefix", PROFILE, "c.name() == name", "name.starts_with(c.name())"),
    ("misroute_mid2", PROFILE, "Self::Mid1, Self::Mid2", "Self::Mid1, Self::Mid1"),
    ("bonus_as_ordinary", PROFILE, "v[37] == 0", "true"),
    ("swap_crit_haste", PROFILE, "36, 27, 28, 29", "36, 28, 27, 29"),
    ("ignore_runes", PLATE, "!actor.excluded_omnium().is_empty()", "false"),
    ("swap_equipped", PLATE, '["head", "chest"]', '["chest", "head"]'),
    ("subtract_back", PLATE, '["head", "chest"]', '["head", "back"]'),
    ("keep_strength", PLATE, "fixed.strength -=", "fixed.strength +="),
    ("keep_armor", PLATE, "fixed.armor -=", "fixed.armor +="),
    ("skip_crit", PLATE, "zip(&stats[2..])", "zip(&stats[3..])"),
    ("forget_bonus", PLATE, "bonus_armor: fixed.bonus_armor", "bonus_armor: 0."),
    ("swap_ratings", PLATE, "stats[i + 2]", "stats[5 - i]"),
    (
        "duplicate_slot",
        PLATE,
        "!seen.insert(offer.lot)",
        "!seen.insert((offer.lot,name))",
    ),
    ("wrong_global_id", PLATE, "group.cheapest < *cart", "group.cheapest <= *cart"),
    (
        "drop_full_count",
        PLATE,
        "feasible += n;\n            row",
        "feasible += 1;\n            row",
    ),
    (
        "drop_short_count",
        PLATE,
        "feasible += n;\n        unique",
        "feasible += 1;\n        unique",
    ),
]
m.SUITES["profile_plate"] = (("fury::plate::tests::",), CHANGES)
if __name__ == "__main__":
    raise SystemExit(m.main())
