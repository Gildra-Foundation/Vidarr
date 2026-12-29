"""One source mutation per run in the temporary crate."""

import mutate_fury as m

ROOT = "fury/rotation/hybrid/horizon/slayer/dynamic/"
QUEUE, STEP = ROOT + "queue.rs", ROOT + "step.rs"
m.SUITES["cancel_retry"] = (
    ("fury::rotation::hybrid::horizon::slayer::dynamic::queue::cancellation::",),
    [
        (
            "conditioned_poll",
            QUEUE,
            "SlayerPoll::Distributed | SlayerPoll::Mean => MS,",
            "SlayerPoll::Distributed | SlayerPoll::Mean => 100 * MS,",
        ),
        (
            "bypass_slayer",
            STEP,
            "&& x.queued.is_none()",
            "&& x.queued.is_none() && self.slayer.is_none()",
        ),
        ("poll_before_queued", STEP, "&& x.queued.is_none()", ""),
        (
            "fixed_instead_of_distributed",
            STEP,
            "return poll::visit(\n                mode,",
            "return poll::visit(\n                SlayerPoll::Mean,",
        ),
        (
            "ignore_expiry",
            QUEUE,
            "Action::CrushingBlow | Action::Bloodbath => m.replaced",
            "Action::CrushingBlow | Action::Bloodbath => true",
        ),
        (
            "drop_fixed",
            QUEUE,
            "SlayerPoll::FixedMs(ms) => u64::from(ms) * MS,",
            "SlayerPoll::FixedMs(ms) => MS,",
        ),
        (
            "remove_retry_floor",
            QUEUE,
            "return Ok((None, retry.max(MS)));",
            "return Ok((None, retry));",
        ),
    ],
)
if __name__ == "__main__":
    raise SystemExit(m.main())
