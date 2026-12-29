"""Recompile each clock or refund mutation separately with the overlap tests."""

import mutate_fury as m

ROOT = "fury/rotation/hybrid/horizon/slayer/dynamic"
STEP = ROOT + "/step.rs"
CLOCK = ROOT + "/step/interval.rs"
TIMING = ROOT + "/timing.rs"
m.SUITES["wild_interval"] = (
    ("fury::rotation::hybrid::horizon::slayer::dynamic::step::interval::overlap::",),
    [
        (
            "merge_expiry_and_grant",
            CLOCK,
            "if self.law.timing.whole_ms {",
            "if false {",
        ),
        (
            "stale_grant_speed",
            CLOCK,
            "speed = self.law.speed(x);\n                }\n                self.law",
            "speed = std::hint::black_box(speed);\n                }\n                self.law",
        ),
        ("drop_hand_floor", TIMING, "new.swing_time).trunc()", "new.swing_time)"),
        (
            "round_dynamic_cooldown",
            TIMING,
            "as f64 * ratio) as u64",
            "as f64 * ratio).round() as u64",
        ),
        (
            "reset_without_surge",
            STEP,
            "self.law.speed.grant(&mut x.speed, Trigger::BlowReset)?;",
            "",
        ),
        (
            "erase_older_debt",
            STEP,
            "if e.reset_blow {",
            "if e.reset_blow { x.s.debt = 0;",
        ),
    ],
)

if __name__ == "__main__":
    raise SystemExit(m.main())
