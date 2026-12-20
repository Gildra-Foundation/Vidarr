# Caching a Retail cooldown predicate

Apply either interval.patch or timestamp.patch alone to the pinned engine
and include this directory. Rebuild sim/cooldown.o. Both retain the
original expression name and actor and keep state per expression. Only
the pure cooldown up/ready lookup is covered. Charges, haste, resets,
cooldown reduction and procs affect it only through the live ready time.
No other readiness check is cached.

The timestamp variant checks both times on every evaluation. The interval
variant also retains a result on forward movement until the deadline.
Moving backwards before the stored time or changing the deadline invalidates
the entry. Even across a reset, identical inputs yield the same result.
Movement back within a previously proven interval remains safe. Equality
at the deadline must return ready. Unknown operators stay untouched.

Compile cooldown_test.cpp as C++17 with assertions enabled. Removing
deadline comparison and including the last instant of an open interval
each failed the generated reset and timeline checks. Both experiments
passed the 54 trace cases and 15,876 samples each. For separate hit counts,
compile with -DROTATION_COUNTS and run one hundred iterations at seed
3241701 on each spec and target count. Read hits then misses on stderr.
Do not enable these counters in timing runs.

| Variant | Hits / reads | Wall seconds, median (range) | CPU seconds, median (range) | Peak KiB | Wins |
| --- | --- | --- | --- | --- | --- |
| Timestamp | 21470 / 308733 | 8.354 (7.015–8.568) → 8.817 (7.331–9.757) | 8.293 (7.006–8.512) → 8.716 (7.160–9.370) | 137308 → 137400 | 1/5 |
| Interval | 300801 / 308733 | 7.381 (7.088–7.669) → 7.292 (6.939–7.988) | 7.365 (7.076–7.651) → 7.266 (6.927–7.757) | 136960 → 137460 | 4/5 |

Each timed run used paired_resources.py with Fury and Fire, 12 calls,
1,200 iterations. Checking the key and updating misses are included in
the measured CPU. The 97.4% hit rate still required reading both operands
of the original comparison. The 1.21% elapsed gain misses the 5% threshold.
Both patches stay offline.
