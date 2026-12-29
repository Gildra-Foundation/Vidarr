"""One real source edit per isolated build. Require the exact test inventory."""

import mutate_fury as m

GEAR = "fury/rotation/hybrid/gear.rs"
MANY = "fury/rotation/hybrid/gear/many.rs"
m.SUITES["shared_confirm"] = (
    ("fury::rotation::hybrid::gear::many::tests::confirmation_",),
    [
        *[
            (field, MANY, f"c.{field} != first.{field}", "false")
            for field in [
                "origin",
                "reserved",
                "width.to_bits()",
                "config.seed",
                "config.groups",
                "config.branch",
                "config.timing",
                "config.duration_us",
                "config.batch_size",
            ]
        ],
        (
            "overlap",
            GEAR,
            "self.origin, self.reserved, groups",
            "self.origin, 0, groups",
        ),
        ("repeat_size", GEAR, "groups <= self.groups()", "groups < self.groups()"),
        ("overwrite_origin", MANY, "origin: first.origin", "origin: first.config.seed"),
        (
            "drop_history",
            MANY,
            "origin: first.origin,\n            reserved,",
            "origin: first.origin,\n            reserved: groups,",
        ),
        (
            "ignore_grant",
            MANY,
            "first.next_round(groups, workers)",
            "first.next_round(groups, first.config.workers)",
        ),
        ("drop_pick", MANY, "(c.finalists, c.pick)", "(c.finalists, None)"),
        ("reverse", MANY, "checks.into_iter().map", "checks.into_iter().rev().map"),
        ("round_width", MANY, "width: first.width", "width: first.width.round()"),
    ],
)
if __name__ == "__main__":
    raise SystemExit(m.main())
