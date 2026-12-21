# Controlled auction pipeline benchmark

Actual client request loop, Jobs, Runner, Planner and disk checkpoints; **no DOM paint, account, real HTTP endpoint or native process**. Upstream/native delays are synthetic and stated in each raw report. Three runs per mode/version. Timings below start at first POST dispatch, excluding fixture setup.

| Profile | Mode | POST → done before / after | Server active before / after | Between-job wait before / after | Health calls before / after |
|---|---|---|---|---|---|
| controlled-fast | quick | 2434.3 / 2433.8 ms | 2105.0 / 1879.3 ms | 286.4 / 324.3 ms | 11 / 2 |
| controlled-fast | full | 2438.7 / 2434.9 ms | 1736.3 / 1624.8 ms | 481.0 / 555.4 ms | 7 / 3 |
| controlled-native300 | quick | 10321.7 / 8796.6 ms | 5651.6 / 5595.7 ms | 4009.0 / 2548.3 ms | 11 / 2 |
| controlled-native300 | full | 7555.6 / 7572.0 ms | 4668.7 / 4656.1 ms | 2630.1 / 2634.1 ms | 7 / 3 |

Every run retains 24 exact compared variants, 25 fixture native requests, the same first server candidate, final item comparisons, selected loadout and exhaustive completion. Fixture measurement: native action list, 1000 iterations, 95% confidence and DPS error 1. These fixture values do not constitute a native precision or production throughput benchmark. In the fast/full flow the earlier first observed partial snapshot contains item90000/DPS1010; the baseline observer first sees a later item90001/DPS1020. Both retain their exact final measurements; first browser-side snapshot identity is not asserted equal.

The fast profile shows no reliable end-to-end speedup: fixed polling hides reduced server work. The 300 ms native / 5 ms health profile crosses a 1500 ms backoff boundary in quick mode; this discontinuity must not be presented as a general speed guarantee. Full mode remains effectively unchanged. Exact completion-delivery tails and next-POST dispatch delays are included in comparison.json; poll sleep totals overlap server work.

Reproduce from apps/web (baseline commit must exist locally; no history is fetched):
```sh
AUCTION_PIPELINE_REPEATS=3 node --experimental-transform-types --no-warnings --import ./tests/auction/resolve.mjs tests/auction/performance/pipeline-phase-benchmark.mjs baseline
AUCTION_PIPELINE_REPEATS=3 node --experimental-transform-types --no-warnings --import ./tests/auction/resolve.mjs tests/auction/performance/pipeline-phase-benchmark.mjs current
# Second profile: add AUCTION_PIPELINE_LABEL=controlled-native300 AUCTION_PIPELINE_HEALTH_MS=5 AUCTION_PIPELINE_NATIVE_MS=300
```
