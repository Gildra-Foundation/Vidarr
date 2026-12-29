"""Mutate the actual clock and haste transitions, then verify restoration."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
import mutate_fury as m

d = "fury/rotation/hybrid/horizon/slayer/dynamic"
p = d + "/racial.rs"
s = d + "/step/interval.rs"
m.SUITES["racial_clock"] = (
    ("fury::rotation::hybrid::horizon::slayer::dynamic::racial::tests::",),
    [
        ("extra_tick", p, "saturating_sub(inactive)", "saturating_sub(inactive - 1)"),
        ("clock_drift", p, "saturating_sub(dt)", "saturating_sub(dt + 1)"),
        ("idle", p, "&& reck == 0", "&& reck != 0"),
        ("no_spin_lock", p, "|| x.spin.remaining != 0", ""),
        ("forget_queue", p, "!x.racial.queued &&", ""),
        ("queue_edge", p, "if wait > window", "if wait >= window && wait > 0"),
        ("premature", p, "if wait > window", "if wait > window + MS"),
        ("early_cd", p, "action.cooldown_ms() * MS", "action.cooldown_ms() * MS - MS"),
        ("lost_count", p, "r.racial_casts += 1.", "r.racial_casts += 0."),
        ("late_swings", p, "self.law.rescale(x, old)?;", "let _ = old;"),
        ("no_haste", d + ".rs", "&& x.racial.live(self.racial) != 0", "&& false"),
        ("skip_expiry", s, "x.racial.live(self.law.racial),", "0,"),
        ("lost_time", s, "r.racial_time += dt.min", "r.racial_time += 0. * dt.min"),
    ],
)
if __name__ == "__main__":
    raise SystemExit(m.main())
