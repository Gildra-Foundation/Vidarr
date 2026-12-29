"""Inject one history, schedule or merge fault at a time into the Rust core."""

import mutate_fury as m

SRC = "fury/rotation/hybrid/gear/many.rs"
EDITS = [
    ("accept_any_pilot", "n != self.pilot", "false"),
    ("accept_other_pilot", "self.pilot == first.pilot", "true"),
    ("accept_other_origin", "self.origin == first.origin", "true"),
    ("accept_other_width", "self.width.to_bits() == first.width.to_bits()", "true"),
    ("accept_other_branch", "self.config.branch == first.config.branch", "true"),
    ("accept_other_timing", "self.config.timing == first.config.timing", "true"),
    (
        "accept_other_duration",
        "self.config.duration_us == first.config.duration_us",
        "true",
    ),
    ("accept_other_limit", "self.config.batch_size == first.config.batch_size", "true"),
    ("accept_middle_pass", "c.groups() != 2 * initial_groups", "false"),
    ("accept_wrong_end", "c.reserved != initial_groups + c.groups()", "false"),
    (
        "trust_previous_seed",
        "Some(c.seed())",
        "super::Stream::following_seed(c.origin, initial_groups, c.groups())",
    ),
    ("start_too_soon", "n.checked_mul(5)", "n.checked_mul(3)"),
    ("allow_small_pilot", "n < 2", "n < 1"),
    ("not_deeper", "groups <= 4 * n", "groups < 4 * n"),
    ("one_extra_block", "end > u32::MAX as usize", "false"),
    (
        "follow_short_pass",
        "following_seed(self.origin, prior, groups)",
        "following_seed(self.origin, self.reserved, groups)",
    ),
    (
        "forget_gap",
        "pilot: n,\n            prior,",
        "pilot: n,\n            prior: self.reserved,",
    ),
    (
        "lose_local_leader",
        "(c.finalists, c.pick, groups)",
        "(c.finalists, None, groups)",
    ),
    (
        "reverse_jobs",
        "checks.into_iter().map(|c| (c.finalists, c.pick, groups))",
        "checks.into_iter().rev().map(|c| (c.finalists, c.pick, groups))",
    ),
]
m.SUITES["aligned"] = (
    ("fury::rotation::hybrid::gear::many::tests::aligned_",),
    [(name, SRC, old, new) for name, old, new in EDITS],
)

if __name__ == "__main__":
    raise SystemExit(m.main())
