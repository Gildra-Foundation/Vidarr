# Forever predicate caches

Use a fresh DEV scorer tree for each zero-context patch, applying it with
patch -p1 before instrumentation. Copy leaf_test.go.txt and memo_test.go.txt
into sim/core with distinct _test.go names. Run go test ./sim/core -run
TestCompiledLeaf. Cache instances belong to a compiled expression in one
rotation. Recompilation discards them. Comparison operator and constant
are fixed for that expression. Only the exact number of active targets and
unmodified rage getter are allowed keys. Even within a single timestamp
the getter must be read before reuse. No reuse for unknown getters, cast
requirements, buff or debuff state, haste, time or cooldowns.

The memo variant stores the last input and answer. A change replaces both.
The table variant stores previously seen answers by exact target count,
including zero. At 64 or more targets it calls the original expression.
No assumption of constant enemy count is required. Re-entering an old state
with an identical integer input is safe. Unknown conditions still execute
with all original side effects and short circuits.

In a separate diagnostic build increment counters at the hit and miss markers
and flush after each fight. Counts below cover the 12 Fury and Fire calls of
paired_resources.py. Both variants matched all 54 full trace cases (15,876
samples each). Removing the key comparison or using the same bit for every
count failed the generated tests. Tests change rage at fixed time, change
target counts, move time backwards, change the seed, exercise comparison
boundaries and force fresh compilation. Original time predicates stay live.

| Trial | Hits / checks | Wall seconds, median (range) | CPU seconds, median (range) | Peak KiB | Wins |
| --- | --- | --- | --- | --- | --- |
| Last value | 8971349 / 9258335 | 4.585 (3.232–5.467) → 4.153 (3.594–5.762) | 4.564 (3.315–5.182) → 4.168 (3.637–5.403) | 83860 → 84372 | 2/5 |
| Target table | 5815003 / 5815021 | 3.357 (3.194–3.701) → 3.553 (3.178–3.833) | 3.422 (3.274–3.747) → 3.636 (3.248–3.859) | 83876 → 83916 | 1/5 |

Each run billed 1,200 iterations. Both include key evaluation, invalidation
and refill costs. Median changes of +9.43% and −5.81% in elapsed speed
failed the win count. Neither patch is in the image build.
