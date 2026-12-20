# How late can a significant gain be ruled out?

This is a negative experiment. No search mode changes. It applies only to
Forever decisions where the only externally relevant effect is replacing
one or both leaders. Independently displayed scores always require completion.
The actual scorer must also supply valid nonnegative finite damage with no
missing samples. Keep errors on the original path.

For N = 750 let k be the known count, m = N − k, p the mean of the k
paired differences and d their unknown final mean. Dropping nonnegative
within-group sums of squares gives

    SSE ≥ k (p − d)² + m (k (d − p) / m)²
    SE ≥ |d − p| sqrt(k / (m (N − 1)))

The existing acceptance test requires gain greater than 1.96 SE for
either leaderboard. When k ≥ 747 the multiplier of |d − p| is greater
than 1.12. A negative prefix therefore excludes a significant positive gain
in exact arithmetic, regardless of the remaining damages, even if they are
all huge. This is a deterministic constraint on the site's decision, not an
estimate of true DPS. At k = 746 the multiplier falls below one. The tests
include an explicit winning continuation after 746 losing fights.

The native decision computes the gain from two separately rounded means
and the dispersion from rounded paired differences. For finite nonnegative
inputs with means A and B, the absolute rounding difference between d and
that gain is bounded conservatively by 1e-12 (1 + A + B). Each subtraction
incurs at most machine epsilon times the sum of magnitudes plus the smallest
subnormal. The native moments accumulate significands exactly. For positive
gain g this allowance is below 1e-10 (1 + B + g). The prototype requires
p below −1e-8 (1 + B), leaving |d − p| above 0.999999 g with ample room
for rounding the standard deviation, square root and threshold. No use
outside the pinned native algorithm. The prototype cannot certify encounter
validity or absence of failures in unseen fights, another reason to keep
it out of the service.

Run record_decisions.py with the cold control arguments and redirect into
a private ledger. Then run bound_replay.py on that ledger. A skipped row
must have produced no update with the original Rust tie breaks, prices,
significance and both incumbent scores. This replay still ran every fight.
It measures proof overhead and counts opportunities before changing any
actual scheduling.

| Market | Decisions | Losses certified at 747 | Potential fights saved | Proof ms, median (range) | CPU ms | Peak KiB |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| Fury 17 slots quick | 44 | 42 | 126 / 47206 | 93.645 (75.994–101.210) | 91.560 | 15304 |
| Small full enhanced | 30 | 26 | 78 / 23250 | 61.890 (46.693–70.422) | 61.276 | 13960 |

Five alternating pairs per ledger. Without the extra check the recorded
decisions took 0.028 and 0.015 ms respectively. Even the theoretical
savings are below 0.34% of the fights, before the cost of splitting
requests. No skips at 32 or 100. All four mutations (four-fight cutoff,
display guard, wrong engine, incomplete identity) failed the tests.

## Positive prefixes and the two incumbent scores

For c = 1.96 sqrt(k / (m (N − 1))), an accepted gain d must exceed
c |d − p| in exact arithmetic. When c > 1 this implies d < c p / (c − 1)
for positive p. The factors 9, 4 and 2.1 round the resulting upper bounds
outward for k = 747, 748 and 749 respectively. The same 1e-8 (1 + B)
padding covers the difference between the two ways of computing gain.
Use the settled receipt cost in copper and require strict defeat against
both incumbents. Keep possible ties, an absent paid incumbent, unknown
costs and all independently displayed rows. This assumes ordinary finite
combat inputs and a known valid continuation, as above.

Run bound_replay.py with the ledger path followed by --both. Each decision
uses the incumbents actually present at that point in the original order.
No skipped row changed either incumbent. Each of the mutations omitting one
objective or shrinking the last coefficient to 0.9 failed a generated test.
Five alternating replays per ledger with and without both checks gave the
following proof costs. Wall and CPU exclude combat.

| Fixture | Theoretical saving | Wall ms, median (range) | CPU ms | Peak KiB |
| --- | ---: | --- | --- | ---: |
| 17 slots quick | 128 / 47206 | 0.015 → 63.702 (58.370–72.397) | 0.017 → 63.693 | 15464 |
| 60 combinations enhanced full | 78 / 23250 | 0.011 → 42.789 (41.450–49.587) | 0.013 → 42.792 | 13920 |
| 224 combinations enhanced quick | 0 / 15550 | 0.005 → 62.475 (52.389–92.766) | 0.007 → 62.466 | 11928 |
| 224 combinations enhanced full | 478 / 176800 | 0.097 → 987.765 (809.076–1136.370) | 0.098 → 987.573 | 31372 |

The four-gold vacant-neck control visited 9 combinations in quick mode
and all 224 in full mode. Both reproduced the original ordered score and
recommendation digests. The DPS winner scored 421.105575 for 33,957 copper
(paired gain error 0.013242). The value winner scored 418.818992 for
11,200 copper (paired gain error 0.007945). On this full market the two
checks together could rule out 187 of 223 challengers, but only after at
least 747 fights each. They do not remove a single initial 650-fight
extension. The theoretical saving of 0.27% cannot justify implementation.
