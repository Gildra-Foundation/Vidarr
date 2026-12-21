# Historical immediate-wake delivery experiment

These rows predate same-turn notification coalescing. See final-report.md for the final candidate measurements and stress-review.md for repeated transport stress.

Baseline: pinned local Git `b0a977b96dac1f005a5bcd2ee0fb48b8fe4c8463`. Candidate: source snapshots and SHA256 manifests beside each raw report. No account or external requests were used.

This executes the actual optimizer `run()` body, Client, Policy, Jobs owned waits, Runner, Planner and durable checkpoint writer. HTTP boundaries and upstream/native responses are deterministic fixtures. It does not execute the DOM, the actual Next route, a real HTTP socket or a native worker. Times below begin at first POST; fixture setup is excluded.

All small profiles have three repeats per mode/version; the large transfer stress has one repeat. All perform the same 25 native-fixture calls with identical native request precision fields. Small profiles produce 24 checked rows. Large profiles produce 960 lots for the same 24 mechanical effects and 25 native-fixture calls, with JSON response transfer delayed by its actual encoded byte length at 1 MiB/s.

## Latency

| Native fixture / rows | Mode | POST→done, old→new | Change | First comparison, old→new | Completed delivery tails sum, old→new |
|---|---|---:|---:|---:|---:|
| 80ms / 24 | quick | 2.430→1.960s | -19.3% | 0.539→0.281s | 0.504→0.055s |
| 80ms / 24 | full | 2.463→1.774s | -28.0% | 0.538→0.289s | 0.725→0.058s |
| 300ms / 24 | quick | 8.799→5.646s | -35.8% | 0.809→0.719s | 3.227→0.050s |
| 300ms / 24 | full | 7.557→4.758s | -37.0% | 0.800→0.722s | 2.854→0.061s |
| 1000ms / 24 | quick | 22.406→17.544s | -21.7% | 2.573→2.130s | 4.903→0.057s |
| 1000ms / 24 | full | 19.662→14.562s | -25.9% | 2.574→2.119s | 5.140→0.060s |
| 1000ms / 960, 1MiB/s | quick | 24.142→22.805s | -5.5% | 2.715→2.328s | 5.939→4.639s |
| 1000ms / 960, 1MiB/s | full | 20.576→21.293s | +3.5% | 2.708→2.263s | 5.650→6.301s |

Completed tails are measured from durable server completion to client parsing the completed response, separately for each job. They are not summed sleep calls. Inter-job waits and client-only continuation dispatch are preserved in comparison.json and every raw row.

## Request and response cost

| Native fixture / rows | Mode | GET old→new | Useful/empty GET old→new | All response bytes old→new | Bytes change |
|---|---|---:|---:|---:|---:|
| 80ms / 24 | quick | 9→22 | 9/0→22/0 | 144,614→318,551 | +120.3% |
| 80ms / 24 | full | 9→20 | 9/0→20/0 | 138,128→232,563 | +68.4% |
| 300ms / 24 | quick | 19→22 | 13/6→22/0 | 255,374→318,551 | +24.7% |
| 300ms / 24 | full | 19→20 | 11/8→20/0 | 245,801→232,563 | -5.4% |
| 1000ms / 24 | quick | 28→22 | 12/16→22/0 | 357,817→318,551 | -11.0% |
| 1000ms / 24 | full | 27→20 | 10/17→20/0 | 325,466→232,563 | -28.5% |
| 1000ms / 960, 1MiB/s | quick | 23→22 | 13/10→22/0 | 9,518,979→10,721,372 | +12.6% |
| 1000ms / 960, 1MiB/s | full | 22→20 | 10/12→20/0 | 8,646,041→8,202,997 | -5.1% |

Useful means the delivered status/result/error differs from the last POST or GET for that job; revision/progress-only changes count as empty. Bytes are uncompressed JSON body bytes and include POST responses, excluding request bodies/headers. Every raw row also includes GET-only and POST-only bytes. The new protocol can deliver more useful snapshots and therefore more requests/bytes for fast jobs. It does not universally reduce traffic.

The large single-run full-search stress is 3.5% slower despite fewer bytes and GETs; quick improves only 5.5%. This is a material limit to any universal speed claim. Smaller-payload native1000 median improvements of 21.7–25.9% support retaining earlier delivery, but the repeated transport investigation and final coalescing results are documented in stress-review.md. No coalescing was included in these historical rows.

## Equality and deadline validation

Exact equality passed across every paired workload for first server candidate, final item IDs/DPS/evaluations, selected loadout, checked-row count, exhaustive flag, native-fixture call count and request precision fields. Legacy polling sometimes coalesces the initial fast publication: its first client-observed candidate can be the next candidate. The new client sees the original first candidate sooner. This observation difference does not change computed measurements or final selections.

The three small-profile candidate snapshots used the initial 10s fetch deadline. Final client adds the intentional 5s server-hold allowance to preserve the original 10s network/transfer allowance: revision waits use 15s; regular/fallback requests retain 10s. This deadline-only fix cannot change their below-deadline successful timings. Large stress uses the final client. Final validated sources and SHA256 hashes are in final-validated-sources/.

Focused client tests passed 14/14, including 11 long-poll cases, legacy recovery/retirement, external abort without job DELETE, old-server downgrade, 429 fallback, transient reconnect, 15s/10s timeout selection, and controlled 5s hold + 7s body transfer. No visual change.

## Reproduce

Run from apps/web, with the baseline commit present locally. The benchmark never fetches Git history. Use the committed harness or the final-validated-sources snapshot (the latter must be restored to the harness path to preserve relative imports).

```sh
export AUCTION_PIPELINE_OUTPUT_DIR=/absolute/output/directory
export AUCTION_PIPELINE_REPEATS=3 AUCTION_PIPELINE_HEALTH_MS=5 AUCTION_PIPELINE_NATIVE_MS=1000
export AUCTION_PIPELINE_LABEL=delivery-native1000
node --experimental-transform-types --no-warnings --import ./tests/auction/resolve.mjs tests/auction/performance/pipeline-phase-benchmark.mjs baseline
node --experimental-transform-types --no-warnings --import ./tests/auction/resolve.mjs tests/auction/performance/pipeline-phase-benchmark.mjs current
```

For native300 set native=300 and label=delivery-native300; for fast set native=80, health=25, label=delivery-fast. For large stress set native=1000, health=5, repeats=1, lots=40 and transfer=1048576 with `AUCTION_PIPELINE_LOTS_PER_EFFECT=40 AUCTION_PIPELINE_TRANSFER_BYTES_PER_SECOND=1048576`, label=delivery-large-native1000. Run summarize.py after all paired artifacts exist.
