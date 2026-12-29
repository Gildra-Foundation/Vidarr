"""Compile one isolated change at a time against the synchronized hand tests."""

import mutate_fury as m

LAW = "fury/rotation/hybrid/horizon/slayer/dynamic.rs"
m.SUITES["wild_sync"] = (
    ("fury::rotation::hybrid::horizon::slayer::dynamic::sync::",),
    [
        (
            "merge_crit_order",
            LAW,
            "if index == 2 && self.timing.whole_ms",
            "if index == 3 && self.timing.whole_ms",
        ),
        (
            "ignore_first_miss",
            LAW,
            "late[i] = true;",
            "late[i] = false;",
        ),
        (
            "use_unconditional_chance",
            LAW,
            "ordinary * crit / e.probability",
            "ordinary * crit",
        ),
        (
            "double_start_first",
            LAW,
            "x.hands[i] = self.period(i, old)?;",
            "x.hands[i] = 0;",
        ),
        (
            "main_always_first",
            LAW,
            "let first = usize::from(x.off_first);",
            "let first = 0;",
        ),
        (
            "drop_older_assignment",
            LAW,
            "due[0] && (x.off_first || !due[1])",
            "due[0] && x.off_first",
        ),
        (
            "keep_order_after_rescale",
            LAW,
            "&& before[1] == x.hands[1]",
            "",
        ),
    ],
)


def replace_production(source, old, new):
    # dynamic.rs declares the external choices tests before the actual law.
    law, marker, tests = source.partition("#[cfg(test)]\nmod tests {")
    if not marker or old == new or law.count(old) != 1:
        raise ValueError(f"expected a unique production site for {old!r}")
    return law.replace(old, new) + marker + tests


m.replace = replace_production
if __name__ == "__main__":
    raise SystemExit(m.main())
