"""One edited Rust core per case, including fresh baseline and restoration tests."""

import mutate_fury as m

SRC = "fury/rotation/hybrid/gear/many.rs"
EDITS = [
    (
        "reuse_focus",
        "self.focused.is_some() || !self.refined_at(n)",
        "!self.refined_at(n)",
    ),
    ("bad_prefix", "c.focused.is_some()", "false"),
    ("wrong_f", "depth.get() != groups", "false"),
    ("accept_3n", "self.groups() == 2 * n", "self.groups() <= 3 * n"),
    ("reject_long", "self.groups() == 4 * n", "false"),
    (
        "other_seed",
        "Some(self.seed()) == super::Stream::following_seed(self.origin, n, self.groups())",
        "true",
    ),
    ("stale_end", "self.reserved == n + self.groups()", "true"),
    ("false_leader", "gap.leader != leader", "false"),
    ("not_paired", "self.pick.ok_or(Error::Stats)?", "self.pick.unwrap_or(0)"),
    ("sign", "-gap.delta_dps, gap.standard_error", "gap.delta_dps, gap.standard_error"),
    ("ignore_late_pair", "for row in rest {", "for row in rest.iter().take(4) {"),
    (
        "marginal_se",
        "-gap.delta_dps, gap.standard_error",
        "-gap.delta_dps, row.score.standard_error",
    ),
    ("reserve_if_clear", "if close.is_empty()", "if false"),
    ("drop_equipped", "id == 0 || id == pick", "id == pick"),
    ("drop_reference", "id == pick || id == leader", "id == leader"),
    ("drop_leader", "id == leader || close.contains(&id)", "close.contains(&id)"),
    ("drop_challengers", "close.contains(&id)", "false"),
    ("keep_all", "close.contains(&id)", "true"),
    ("lose_ids", "self.finalists.iter().map(|row| row.0)", "0..self.finalists.len()"),
    (
        "forget_plan",
        "self.focused = std::num::NonZeroUsize::new(groups);",
        "self.focused = None;",
    ),
]
m.SUITES["focus"] = (
    ("fury::rotation::hybrid::gear::many::focus::",),
    [(name, SRC, old, new) for name, old, new in EDITS]
    + [
        (
            "unaligned",
            "fury/rotation/hybrid/gear.rs",
            "self.focused.is_some() || workers == 0",
            "workers == 0",
        )
    ],
)

if __name__ == "__main__":
    raise SystemExit(m.main())
