"""One source mutation per run in the temporary crate."""

import mutate_fury as m

ROOT = "fury/rotation/hybrid/horizon/slayer/dynamic/"
QUEUE = ROOT + "queue.rs"
m.SUITES["charge_deadline"] = (
    ("fury::rotation::hybrid::horizon::slayer::dynamic::queue::charges::",),
    [
        (
            "old_recharge_guard",
            QUEUE,
            "(x.s.debt > cutoff || x.queued.is_some())",
            "(x.s.debt > cutoff)",
        ),
        (
            "defer_fresh_cast",
            QUEUE,
            "x.s.debt > cutoff || x.queued.is_some()",
            "x.s.debt >= cutoff || x.queued.is_some()",
        ),
        (
            "extend_after_rescale",
            QUEUE,
            "x.last_charge && (x.s.debt > cutoff",
            "true && (x.s.debt > cutoff",
        ),
        (
            "dequeue_before_check",
            QUEUE,
            "let queued = x.queued;",
            "let queued = x.queued.take();",
        ),
        (
            "double_guard",
            QUEUE,
            "cutoff.saturating_sub(MS)",
            "cutoff.saturating_sub(2 * MS)",
        ),
        (
            "retain_on_haste",
            ROOT + "timing.rs",
            "x.last_charge = false;",
            "x.last_charge = true;",
        ),
    ],
)
if __name__ == "__main__":
    raise SystemExit(m.main())
