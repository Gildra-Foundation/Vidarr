# Checking whether a Forever action can enter the queue

These two patches are independent experiments in sim/core/apl_action.go.
The early patch tests cooldowns before predicates only for explicitly
recognized, side-effect-free expression trees. The late patch evaluates the
original condition first, then tests live timers and charges. Both cover
only concrete spell casts. Both return to the original path for class
callbacks and cast requirements. They use the maximum of the spell and
shared timers, which is a lower bound on the actual rotation delay including
a pending hardcast. A spell exactly at the 400 ms queue boundary is eligible.
Recheck on each visit so a reset, reduction or recharge takes effect immediately.

Copy leaf_test.go.txt and skip_test.go.txt into sim/core as _test.go sources.
Apply one patch at a time with patch -p1 and run go test ./sim/core -run
TestCompiledLeaf. Changing the strict queue comparison to inclusive failed
both builds. The tests exercise timer changes, shared locks, same-time resets,
negative time, extra conditions, cast requirements and impure APL calls.
The full trace grid matched for both variants on all 15,876 samples each.

For diagnostics increment counters at the checks and skip markers in an
untimed build on the 12 Fury and Fire calls. The denominator is eligible
visits at that particular location, so the two percentages cannot be
compared directly. Timings use separate builds without those increments,
1,200 iterations in each of five alternating pairs.

| Variant | Skips / eligible visits | Wall seconds, median (range) | CPU seconds, median (range) | Peak KiB | Wins |
| --- | --- | --- | --- | --- | --- |
| Early | 1892701 / 3858417 | 3.807 (3.469–5.582) → 4.368 (3.595–5.419) | 3.846 (3.546–5.066) → 4.338 (3.657–5.105) | 83772 → 82512 | 2/5 |
| Late | 2114397 / 2193755 | 5.248 (3.454–6.089) → 4.603 (3.308–6.387) | 4.851 (3.523–5.224) → 4.394 (3.350–5.623) | 84096 → 84216 | 3/5 |

Late rejection avoids many calls that would fail during normal queue handling.
Neither reached four wins. Both remain offline.
