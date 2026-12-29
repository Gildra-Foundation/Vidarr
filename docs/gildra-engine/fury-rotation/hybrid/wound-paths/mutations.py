"""One source edit per isolated build. Run with the slayer-audit feature."""

import mutate_fury as m

BASE = "fury/rotation/hybrid/horizon/"
DOTS = BASE + "slayer/dynamic/dots.rs"
INTERVAL = BASE + "slayer/dynamic/step/interval.rs"
STEP = BASE + "slayer/dynamic/step.rs"
m.SUITES["wound_paths"] = (
    ("fury::rotation::hybrid::horizon::slayer::dynamic::dots::paths::",),
    [
        ("miss_refresh", DOTS, "model.cold.filter(|_| blood_crit)", "model.cold"),
        (
            "wrong_carry",
            DOTS,
            "3 * u64::from(duration) / 10",
            "2 * u64::from(duration) / 10",
        ),
        (
            "reset_phase",
            DOTS,
            "if self.left == 0 {\n            self.period = period;",
            "if true {\n            self.period = period;",
        ),
        (
            "no_fraction",
            DOTS,
            "ticks += f64::from(self.period - self.next)",
            "ticks += 0. * f64::from(self.period - self.next)",
        ),
        (
            "unconditional_enrage",
            DOTS,
            "gushing * bleed.damage[up]",
            "gushing * bleed.damage[1]",
        ),
        (
            "double_borne",
            DOTS,
            "gushing * bleed.damage[up] * overwhelmed",
            "gushing * bleed.damage[up] * scale",
        ),
        (
            "wrong_avatar",
            DOTS,
            "usize::from(model.avatar) << 2",
            "usize::from(reck) << 2",
        ),
        (
            "skip_fraction_in_audit",
            DOTS,
            "ticks[mode] += gushing;",
            "ticks[mode] += gushing.floor();",
        ),
        (
            "merge_without_probability",
            BASE + "audit.rs",
            "*cell += value * p;",
            "*cell += value;",
        ),
        (
            "old_boundary",
            INTERVAL,
            "let boundary = dt == change",
            "let boundary = false",
        ),
        ("double_reward", INTERVAL, "+ r.gushing", "+ 2. * r.gushing"),
        ("icd_bypass", STEP, "e.blood_crit && x.cold == 0", "e.blood_crit"),
        ("fixed_rage", STEP, "gain.points() + c.rage.points()", "gain.points() + 4."),
    ],
)
if __name__ == "__main__":
    raise SystemExit(m.main())
