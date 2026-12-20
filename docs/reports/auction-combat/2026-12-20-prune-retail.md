# Retail calibration regression gate

[Controls](2026-12-20-prune-controls.md) · [Overlap measurements](../../../scripts/auction-combat/prune/overlap.md)

Worker change 0671c2acf1. Each trial starts an empty two-CPU DEV worker
container using the same image 2532c63c2f63, with the original or candidate
Go binary mounted. The pinned SimC and web WASM stayed identical. Run the
serial retail-simc.mjs paid shoulder control with vacancy and GEAR_TEST_WEIGHTS
cold or warm. Alternate AB, BA, AB, BA, AB for each. Compare the saved scores
and winners byte for byte to the live DEV control. All 20 matched, including
the two confirmed results. This is a bounded six-offer market, not all slots.

Both cases have 12 measured calls and 5100 planner iterations. Cold spends
another 1600 on weights. Prepared spends 1700 before click and 5000 after.
Neither endpoint case has an in-flight overlap. No fight reduction expected
in these regression controls. The overlap experiment measures the actual
savings when a search overtakes a still-connected preparation.

Medians [min, max] in seconds except memory. CPU from cumulative container
usage. Memory is the final container observation, not peak. The separate
overlap trials report peak RSS. The final column counts trials with a
smaller candidate measurement. Other experiments ran on the same host.

| Measurement | Before | After | Lower |
|---|---|---|---|
| cold click | 24.295 [24.077, 35.691] | 24.365 [23.153, 28.098] | 4 / 5 |
| cold CPU | 23.949 [23.769, 33.350] | 24.079 [23.000, 27.107] | 4 / 5 |
| cold final MiB | 12.754 [6.875, 47.457] | 7.062 [6.973, 8.141] | 3 / 5 |
| warm click | 18.824 [16.804, 22.287] | 18.277 [16.080, 19.154] | 4 / 5 |
| warm prep | 6.205 [5.399, 6.990] | 6.236 [5.306, 6.498] | 3 / 5 |
| warm total | 25.495 [22.203, 28.491] | 24.348 [21.386, 25.651] | 4 / 5 |
| warm CPU | 25.187 [22.091, 27.625] | 24.022 [21.315, 25.157] | 5 / 5 |
| warm final MiB | 7.047 [6.832, 19.117] | 7.152 [6.926, 9.285] | 3 / 5 |
