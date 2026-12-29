"""One real source change per compilation, plus original and restored controls."""

import mutate_fury as m

BASE = "fury/rotation/hybrid"
MANY = BASE + "/gear/many.rs"
REDUCE = BASE + "/horizon/solve/shortlist.rs"
m.SUITES["shared_picks"] = (
    (
        "fury::rotation::hybrid::gear::many::tests::",
        "fury::rotation::hybrid::gear::tests::direct_pairs_match_a_separate_run_with_the_frozen_pick_equipped",
    ),
    [
        ("other_build", MANY, "if !same_build", "if false"),
        (
            "other_weapon",
            MANY,
            "row.weapons.map(hands) != base.weapons.map(hands)",
            "false",
        ),
        ("other_target", MANY, "target(row) != target(base)", "false"),
        ("other_race", MANY, "row.race != base.race", "false"),
        ("other_gear", MANY, "local == 0 && id != 0", "false"),
        (
            "merge_armor",
            MANY,
            "item.armor, item.bonus_armor",
            "item.armor + item.bonus_armor, 0.",
        ),
        (
            "round_strength",
            MANY,
            "item.strength, item.armor",
            "item.strength.floor(), item.armor",
        ),
        ("strict_limit", MANY, "id > config.batch_size", "id >= config.batch_size"),
        ("skip_self", MANY, "score.gain = paired[&(0, 0)];", ""),
        (
            "reverse_pairs",
            REDUCE,
            "(self.damage[base], time), (self.damage[compared], time)",
            "(self.damage[compared], time), (self.damage[base], time)",
        ),
        ("global_reference", REDUCE, "self.damage[base]", "self.damage[0]"),
        ("wrong_recheck", MANY, "reserved: config.groups", "reserved: 0"),
        ("wrong_seed", MANY, "origin: config.seed", "origin: config.seed+1"),
    ],
)
if __name__ == "__main__":
    raise SystemExit(m.main())
