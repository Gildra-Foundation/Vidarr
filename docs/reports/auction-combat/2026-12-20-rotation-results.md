# Rotation and finalist experiments on DEV

20 December 2026. Base 3b5d01d4fa. See [inputs and versions](2026-12-20-rotation-controls.md)
and [offline reproduction](../../../scripts/auction-combat/rotations/README.md).
The 20–40 second target was missed. No prototype met the release gates.
The live engines, CPU quotas, samples and search rules remain unchanged.

## First search

Fury on EU111, 17 slots, 10,000 gold, vacant neck, quick search. This
control visits 72 configurations. It does not enumerate the entire market.
Five alternating pairs per start type, fresh isolated processes, empty
fight caches at the start of every trial. Preparation creates only that
trial's weights and reusable work. Each pair uses the same market, two
scorer streams and 750 samples per finalist. Shared host load varied,
including other benchmark activity during the first pairs. All runs are
included. No browser, external queue or network latency in these timings.

The only candidate tested end to end shares an already verified combat
result for a narrowly audited pair of necklaces. Each of four equivalent
pairs saves a 650-fight extension. Receipts, eligibility, the 100-fight
screens and ranking still run independently. All 44 decisions, including
per-fight damage, prior leaders, equipment, price, error and result,
matched the original ledger in every run.

| Measure | Control, median (range) | Experiment, median (range) | Wins |
| --- | --- | --- | ---: |
| Cold click, s | 82.361 (79.477–103.073) | 78.982 (74.591–109.145) | 3/5 |
| Cold process including setup, s | 85.123 (82.222–106.091) | 81.664 (77.263–112.105) | 3/5 |
| Cold CPU, s | 162.050 (157.695–198.353) | 155.506 (147.938–205.026) | 3/5 |
| Cold peak child RSS, KiB | 357400 (357172–357444) | 357328 (357212–357404) | |
| Weight preparation, s | 14.944 (14.080–16.722) | 14.536 (14.377–22.069) | 2/5 |
| Prepared click, s | 66.862 (65.100–76.824) | 67.614 (62.270–78.912) | 2/5 |
| Preparation plus click, s | 81.898 (79.848–93.546) | 82.150 (76.735–100.981) | 2/5 |
| Prepared process including setup, s | 84.581 (82.508–96.330) | 84.843 (79.328–104.048) | 2/5 |
| Prepared CPU, s | 161.721 (158.829–181.516) | 161.374 (152.046–192.304) | 2/5 |
| Prepared peak child RSS, KiB | 358084 (357920–358260) | 358204 (357956–358272) | |

CPU includes child scorers. Process measurements start inside Python with
the experiment ledger and include checks and market loading. Each row is
aggregated independently. The medians of phases need not sum to the total.

Cold work fell from 47,206 to 44,606 fights and 431 to 429 requests.
Prepared work fell from 39,046 to 36,446 fights and 261 to 259 requests
after 8,160 preparation fights. Splitting odd batches leaves 51 cold
or 33 prepared batches on each side. The 5.51% reduction in total fights
gave 4.10% lower cold median time, missing both the 5% and 4/5 gates.
Prepared click time rose 1.12%. The experiment does not justify a general
identity rule or a service rollout.

The cold control spent median 58.36 s simulating builds, 20.16 s on stat
weights, 1.01 s on weapon weights and 1.51 s on the profile. Even removing
weight preparation entirely would leave combat above the target.

## Decisions and evidence

All links below point to independent test patches and reports. The shared
54-case trace matrix covers Fury, Fire and Shadow, three seeds, one and
three targets and 32/100/750 iterations. All 12 engine variants matched
15,876 samples each with action, time and random stream fingerprints.
These checks cannot establish correctness for all future game content.

1. [Typed getters, target opcodes, jumps and fused chains](../../../scripts/auction-combat/rotations/rotation-retests.md)
   failed to reproduce the threshold over repeated runs.
2. [Forever exact-input caches](../../../scripts/auction-combat/rotations/forever-cache.md)
   and [Retail cooldown caching](../../../scripts/auction-combat/rotations/retail-cache.md)
   produced high hit rates with expensive validation relative to the original checks.
3. [Forever cast gates](../../../scripts/auction-combat/rotations/forever-skip.md)
   missed the win count. [Retail queue checks](../../../scripts/auction-combat/rotations/retail-skip.md)
   gained only 2.28% on the release-style BOLT build.
4. [Passive neck sharing](../../../scripts/auction-combat/rotations/neck.md)
   was limited to the audited fixture. [Paired loss bounds](../../../scripts/auction-combat/rotations/proof.md)
   cannot skip any 650-fight extension. The [Retail replay](../../../scripts/auction-combat/rotations/retail-finalists.md)
   found no duplicate or removable final requests in either paid fixture.
   The Retail controls are single-slot, not a 17-slot speed claim.

All experiment commits from 8d708b075e through 293bedf2f2 are on dev.
The DEV auction pages and Forever public endpoint returned 200, Retail
returned 401 for a guest and the simulation health check reported two
lanes. All three services were healthy. Live DEV worker calls used the
existing engine. No authenticated Retail user flow was exercised.

## Rollback

There is no service or data migration to roll back. The patches are inert
outside disposable engine trees. To retire the experiments, revert only the
experiment commits listed by git log 3b5d01d4fa..293bedf2f2 and this
report, newest first. Keep unrelated work and private controls outside Git.
