# Rotation specialization, all timing series

Each run uses the matching release-style build without counters, 12 calls,
1,200 iterations per run with Fury and Fire. Fixed seeds and settings are
listed in README.md. Repeated series on the shared machine resolve conflicting
initial timing signals. Include every completed five-pair series, especially
the slower ones. The comparison uses medians of both sides, with the paired
win count as a separate gate against changing host load.

| Variant | Wall seconds, median (range) | CPU seconds, median (range) | Peak KiB | Wins |
| --- | --- | --- | --- | --- |
| Forever typed leaf | 5.129 (3.542–7.700) → 5.063 (3.451–8.467) | 4.926 (3.593–5.861) → 4.826 (3.518–5.723) | 84328 → 83972 | 17/25 |
| Forever target opcode | 4.271 (3.218–6.563) → 4.243 (3.394–6.109) | 4.243 (3.295–5.588) → 4.256 (3.461–5.598) | 84008 → 83906 | 10/20 |
| Retail jumps | 13.416 (7.383–24.907) → 12.846 (7.583–20.926) | 11.872 (7.374–12.840) → 11.754 (7.527–12.927) | 137344 → 137772 | 9/15 |
| Retail fused chain | 10.818 (7.579–18.095) → 10.427 (7.469–17.074) | 10.297 (7.560–12.172) → 10.202 (7.420–12.118) | 137332 → 137688 | 6/10 |

The most recent Retail retests gave −4.83% and −8.13% respectively.
The typed leaf improved elapsed time by 1.28% across all series and the
target opcode by 0.67%. Neither improved consistently. No service changes.

## Reproducing the Forever variants

Apply leaf.patch or inline.patch alone with patch -p1 on a disposable
scorer source tree. Copy leaf_test.go.txt into sim/core as a _test.go file.
Run go test ./sim/core -run TestCompiledLeaf -bench BenchmarkCompileLeaf
-benchtime=250ms -count=5. For instrumented builds apply the trial before
instrument.py. Keep the existing PGO profile and scorer flags.

The first variant specializes concrete comparison getter types and the
operator at branch construction. The second emits two direct opcodes for
active target comparisons. Both are scoped to one action compilation and
fall back to the original dispatch for other leaves. They read changing
operands at the original point in the expression. Group rebinding and
finalization recreate the branches. No interpretation of user code or
cross-character plan reuse. The tiny one-comparison compilation benchmark
took median 137 ns in the control, 191 ns for typed leaves and 189 ns for
direct opcodes. One additional allocation for the typed leaf. Both matched
all 15,876 samples and fight traces per variant. Replacing equality with
inequality or changing the strict target boundary to inclusive failed
TestCompiledLeaf.
