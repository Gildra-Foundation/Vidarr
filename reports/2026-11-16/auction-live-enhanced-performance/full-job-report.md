# Complete offline auction job: real recorded market, native SimulationCraft

The timed job runs the actual search preparation, entire full-task orchestration, ordinary equipment comparisons, assembly, exhaustive enhancement traversal, publication, and real SearchStore/Jobs persistence. `endpoint` rows additionally invoke the actual API POST and GET handlers with actual Request/NextResponse objects. POST must return 202, final GET 200, and the final enhancement completion must exist on disk.

This is **an offline complete-job benchmark, not a production browser-to-result latency measurement**. Authentication/ownership use an isolated fixture account; profile, complete realm market, public catalog/details, item references, and commodity ladders come from recorded real public responses. Those transports are local; there is no production account/session or market job. Native mode sends real requests to an isolated local worker. Replay mode reuses exact recorded native responses, including batch regrouping by exact variant key for metadata. Browser rendering, network RTT to remote public sources, module startup, and process startup are outside the timer. Input preparation includes loading/decoding the saved inputs; wall time equals that preparation plus accepted job through durable result (plus final API JSON read on endpoint rows).

Input: Fury, level 90, single-target 120 seconds, objective DPS, explicit full enhanced. Default additional scenario list is empty, so there are no optional AoE/execute validation calls. The full realm snapshot contains 18,480 auction lots. The shoulder 500g budget includes 6,658 affordable lots and 1,876 item IDs before eligibility discovery; it yields six physical options, five native-resolved variants and seven equipment selections including retained gear. There is no top-N truncation. Rejected/unmatched references remain visible through dataComplete=false; completion means the supported domain has been exhausted, not complete game enhancement/catalog coverage. The recorded market timestamp is 2026-11-18T21:23:38Z; the harness clock starts at 21:58:30Z and advances with real elapsed time so freshness checks execute against the historical snapshot.

## Results

Single runs unless indicated; no claim of statistical confidence from these timings. During part of the capacity1 NECK run the shared host had loadavg11.6/8logicalCPUs and native process utilization around79%; local reliability checks were still finishing. That configuration pair is observational and can overstate the capacity speedup. The separate cap2/serial-enhancements control is the patch-specific comparison. Before is 30280ff234453a8d8f61ec9c75b14302deff7693. PR19 is pinned merged revision 4714411ff6827e7344db44baa68c9002c17ec67c. Pair rows, if present, identify exact working-tree source hashes in JSON. The single-permit worker is 58991 (CPU affinity 0-7 during shoulder runs; subsequently isolated to0,1 for the exploratory all16 run); the two-permit worker 58992 is pinned to cores 3,4. Shoulder runs had exclusive native use. Positive NECK comparisons use the same v3 binary and fixed CPU3,4, capacity2 on58993 versus capacity1 on58995; another small all16 exploration may run on separate CPU6,7. They share the host and storage, so the single pair is not a controlled multi-sample confidence interval. Thread/iteration settings are unchanged; this is not a threads=2 experiment.

| Run | Full wall incl. preparation | Job wall | API | Native sims | Search saves | Job saves | Completed/durable |
|---|---:|---:|---|---:|---:|---:|---|
| before-native | 63.310s | 62.544s | —/— | 15 | 221 | 281 | completed/True |
| pr19-endpoint-native | 49.832s | 49.075s | 202/200 | 15 | 89 | 106 | completed/True |
| before-replay | 16.809s | 16.107s | —/— | 15 | 209 | 276 | completed/True |
| endpoint-replay | 6.800s | 6.085s | 202/200 | 15 | 78 | 102 | completed/True |
| neck-v3-endpoint-native | 134.419s | 133.662s | 202/200 | 69 | 153 | 181 | completed/True |
| neck-v3-serial-endpoint-native | 292.112s | 291.312s | 202/200 | 69 | 209 | 235 | completed/True |
| neck-v3-enhancement-serial-endpoint-native | 237.688s | 236.910s | 202/200 | 69 | 194 | 219 | completed/True |
| neck-v3-parallel-repeat-endpoint-native | 165.680s | 164.866s | 202/200 | 69 | 153 | 185 | completed/True |

PR19 native endpoint full wall is 21.3% below before in this pair. The original before run starts at queue admission rather than API POST; PR19 includes POST/GET (POST admission 31.7ms). This boundary is explicit rather than presented as a precisely paired HTTP transport measurement.

Exploratory all16/5g legacy metadata-v2 run stopped incomplete after 427.68s process elapsed: discovery 398 lots/55 IDs, ordinary20native measurements and assembly99native measurements/354combination checks; enhancement had not begun. This is not a completed job timing, not an ETA, and not a bound for the corrected v3 domain. It had concurrent benchmark CPU activity and an affinity correction. Its durable checkpoint and aggregate progress are preserved in all16-5g-legacy-partial-checkpoint and all16-5g-legacy-partial.json.

Corrected metadata-v3 positive NECK100g complete endpoint: 134.419s including preparation, 133.662s POST through terminal GET, 69 native simulations, 39 equipment selections, 38 physical options. Full 18,480-lot market yields 2,706 affordable lots/742 IDs before eligibility, 226 details, 15 resolved variants; dataComplete remainsfalse for the recorded rejected/unknown data. All 53 real gem-insertion measurements and all 58 pure-stage trace measurements exactly match the independent functional serial stage trace (DPSmean/error/count/confidence/engine). Here positive means verified natural sockets and actual gem simulations, not a positive DPS upgrade: the final measured recommendation retains existing gear (zero purchase cost/delta). Its 215.5s stage-only wallclock is not used for speedup: that run had a mid-run affinity change and excludes ordinary equipment search.

Same-domain complete-job comparison: capacity1 292.112s → capacity2 134.419s, 54.0% lower wall time. Both complete native jobs retain 69 exact requests, unchanged 750 iterations/native action list and identical terminal leaders, costs, completeness and uncertainty. Native binarySHA and all CPUaffinities are saved in the two source-proofJSON files.

Patch-specific control, same cap2 native worker and pinned v3 source: ordinary comparisons retain2-way concurrency in both runs; the benchmark overrides only Runner→advanceAuctionGearExhaustiveEnhancements input.simulationConcurrency to1 in the control (including its serial slice budget), with no product edits. Serial enhancements 237.688s → paired enhancements 165.680s: 30.3% less observed full-job wall time. Both have 69 native requests and identical measured leaders/costs/uncertainty. This uses the adjacent normal repeat when present, rather than selecting the fastest normal observation. It is one pair on a shared host, not a confidence interval.

Second normal cap2 complete-job observation: 165.680s, versus first 134.419s. These two observations show shared-host variability; no pXX/median/population claim. All 69 native request metrics and terminal recommendations remain exact.

All shoulder terminal comparison and enhancement recommendation objects compare exactly across before/current and replay/native. The original enhanced-only artifact exercised 11 native calls; a whole job requires 15: one baseline, five ordinary bare equipment comparisons, and nine enhancement comparisons. Native requests retain 750 iterations and the original native action list. All 15 keyed before/current native mean/error/count/confidence/engine tuples agree exactly; raw rounded `dps` is not substituted for `dpsMean`.

Time-based slices legitimately change the number of turns, publications, and writes between native and replay: native execution consumes the same per-turn budget that replay mostly leaves available. Therefore replay isolates orchestration/persistence cost under its own scheduling; it is not added arithmetically to native times. Inclusive stage totals and overlapping transport totals must not be summed into wall time.

The early `full-job-native.json` (51.049s) and `full-job-replay.json` (5.900s) are retained as supplementary evidence. They inherited a synthetic health concurrency=2 from the test harness while worker58991 actually advertised1. Their native measurements and final outputs are exact, but the clean endpoint control now performs a real health request. `full-job-native-capture.json` includes repeated archive file writes and is excluded from headline timings. Clean runs save the full HTTP archive only after the timed job completes.

## Reproduce

Run from the repository with its existing Node dependencies. The scripts intentionally assert that no service state directory is configured, create a new temporary persistence directory, and remove it afterwards. Use only the isolated workers and coordinate their exclusivity. Recorded inputs must remain at their original paths; no token is required.

```sh
FULL_BENCH_MODE=native FULL_BENCH_ENDPOINT=1 \
FULL_BENCH_LABEL=pr19-endpoint-native \
FULL_BENCH_RECORDING=full-job-pr19-endpoint-transport.json \
FULL_BENCH_REF=4714411ff6827e7344db44baa68c9002c17ec67c \
ROTATION_WORKER_URL=http://127.0.0.1:58991 \
node --experimental-transform-types --no-warnings \
 --import ./apps/web/tests/auction/resolve.mjs \
 --import ~/Documents/Codex/2026-11-16/new-chat/outputs/auction-live-enhanced-performance/full-job-source-loader.mjs \
 ~/Documents/Codex/2026-11-16/new-chat/outputs/auction-live-enhanced-performance/full-job.mjs
```

Use `FULL_BENCH_MODE=replay` with the same archive for replay. For all16/5g add `FULL_BENCH_SLOTS=all FULL_BENCH_BUDGET_COPPER=50000` and a separate archive/label. For current two-worker code omit FULL_BENCH_REF, use FULL_BENCH_WORKER=http://127.0.0.1:58993 and set ROTATION_WORKER_URL to that same address. For the positive socket case use FULL_BENCH_FIXTURE=prepared-neck100-v3-lvl90.json on native metadata-v3 worker58993; this still loads the entire realm market rather than prepared fixture options. For the serial-enhancements control add FULL_BENCH_ENHANCEMENT_CONCURRENCY=1; this is solely a benchmark override of the exact-helper input, leaving ordinary concurrency at the actual worker capability. Preserve separate archives. Historical source loading covers all wow TypeScript modules except gearCompatibility (its only relevant addition is the conservative summary helper that historical discovery does not call). Runner/Jobs/route source is loaded from the selected commit; detailed source hashes accompany every report.
