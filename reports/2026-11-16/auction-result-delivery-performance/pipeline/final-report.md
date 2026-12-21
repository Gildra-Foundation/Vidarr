# Final auction result delivery measurements

The final candidate delivers durable updates through owned revision waits and coalesces successful notifications for one event-loop turn. It preserves the first useful publication, full checkpoint accuracy, existing reconnect and explicit cancellation ownership. Revision waits allow 5s server holding plus the original 10s network/transfer allowance; normal and fallback requests remain 10s.

**Recommendation: retain the final candidate for earlier quick/default results and lower polling latency. Do not claim universal acceleration or lower traffic.** The repeated uncompressed large-body full-search stress is 3.9% slower than legacy; same-turn notification coalescing does not remove that case. Configured gzip-sized transport improves both modes substantially.

## Final candidate versus pinned baseline

All medians have three repeats per mode/version. All native fixtures delay each of the same 25 measurements by 1000 ms. Every measured request uses the same native action-list/precision fields. Durations start at the first POST, excluding fixture setup.

| Workload | Mode | POST→done old→final | Time change | First comparison old→final | GET old→final | Changed/empty GET old→final | Raw bytes old→final | Encoded bytes old→final |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 24 rows, identity | quick | 22.406→17.523s | -21.8% | 2.573→2.124s | 28→21 | 12/16→21/0 | 357,817→292,140 | 357,817→292,140 |
| 24 rows, identity | full | 19.662→14.579s | -25.9% | 2.574→2.122s | 27→20 | 10/17→20/0 | 325,466→232,563 | 325,466→232,563 |
| 960 rows, gzip at1MiB/s | quick | 21.622→18.328s | -15.2% | 2.587→2.158s | 27→21 | 13/14→21/0 | 11,840,519→9,851,219 | 174,200→142,494 |
| 960 rows, gzip at1MiB/s | full | 20.427→15.298s | -25.1% | 2.593→2.151s | 27→20 | 11/16→20/0 | 11,793,865→8,202,997 | 173,242→118,855 |
| 960 rows, identity at1MiB/s | quick | 24.296→22.221s | -8.5% | 2.702→2.266s | 23→21 | 13/10→21/0 | 9,518,979→9,851,219 | 9,518,979→9,851,219 |
| 960 rows, identity at1MiB/s | full | 20.664→21.466s | +3.9% | 2.704→2.285s | 22→20 | 10/12→20/0 | 8,646,041→8,202,997 | 8,646,041→8,202,997 |

Changed means delivered status/result/error differs from the prior POST or GET; a terminal status with the same result still counts changed. Duplicate-result retransmissions are separately measured by actual result hash in stress-review.md and stress-comparison.json. Bytes include all GET and POST JSON response bodies, excluding request bodies/headers. Raw bytes are exact JSON lengths; gzip encoded bytes are exact gzipSync(JSON) lengths. Each raw row also reports GET-only/POST-only bytes.

## Why the uncompressed full stress regresses

The original single paired regression was repeatable. Legacy full POST→done range was20.648–20.754s; immediate revision wake range 21.388–21.537s. With final same-turn coalescing the range was 21.396–21.482s. These ranges do not overlap.

Actual per-response traces show four full search result bodies sent once as running and again as completed. Their raw lengths are 131,767;537,291;826,340;866,898 bytes. The runner performs another checkpoint write between the useful publication and durable terminal status, crossing event-loop turns. The one-turn coalescer therefore cannot combine these pairs. At 1 MiB/s the terminal retransmissions extend completion observation despite a lower total byte count than legacy polling. A larger wall-clock delay was not introduced to hide this case.

Coalescing does improve quick mode in this exact whole-pipeline fixture: immediate-wake median 22.977s→final22.221s and raw bytes 10,721,372→9,851,219, eliminating one 870,153-byte duplicate assembly response. Full is neutral against immediate wake (same 20 GETs and 8,202,997 bytes).

## Compression evidence and limits

Root verified the production web build required-server-files.json has compress:true; installed Next router-server enables compression middleware unless false, and JSON API responses are not marked no-transform. This is configured-compression evidence only: no authenticated owned production response was fetched. Gzip transfer is a reproducible modeled profile, not a production speed claim. The uncompressed identity profile remains a valid worst case.

The harness executes the actual optimizer run loop without DOM, Client, Policy, Jobs owned waits, Runner, Planner, and durable checkpoint writer. HTTP ownership/GET/POST boundaries are implemented by an offline fixture, not the actual Next route or a real socket. Upstream/catalog/native facts are deterministic synthetic fixtures. No account, live jobs, external requests or native process was used. Production native accuracy is not inferred from synthetic DPS values; equality verifies unchanged requests, measurements and selections.

Exact equality passed in every paired workload for first server candidate, final item IDs/DPS/evaluations, selected loadout, checked-row count, exhaustive flag, native-call count and precision request fields. Fast historical polling sometimes coalesces the first publication; the revision client observes the original first candidate sooner.

## Provenance and reproduction

Baseline is pinned local Git b0a977b96dac1f005a5bcd2ee0fb48b8fe4c8463; no history fetch occurs. Final Jobs SHA256 e1313c4fd6710dafb1855ae966276a37218ef9b91ea2d91b5025c7c1aa178423. Final Client SHA256 90e2a36d330d5b6318bfe206b5be0ba530a20ea520ca1e572002971164c121f9. Every raw report embeds source hashes and saves its corresponding sources. Final validated source snapshots and a full hash manifest are in final-validated-sources/.

Files for every table row are listed in final-comparison.json. Frozen immediate-wake sources: current-delivery-large-native1000-sources/. Frozen final sources: coalesced-frozen-sources/. The historical fast/native300 and initial native1000 numbers in report.md predate coalescing and are not the final-code headline.

Reproduce from apps/web using pipeline-phase-benchmark.mjs; commands and environment are in report.md. For final code set AUCTION_PIPELINE_CURRENT_SOURCE_DIR to coalesced-frozen-sources. For final 24-row profile use label delivery-final-native1000, repeats 3, health 5, native1000. For large final profiles use lots 40, transfer 1048576; set transfer encoding gzip for compressed sizing or identity for worst case. summarize-final.py and summarize-stress.py regenerate these comparisons from raw artifacts.

Focused client regressions: 14/14 pass, including 11 long-poll cases, abort, old-server downgrade, 429 fallback, reconnect, identity fences, 15s/10s deadlines and controlled 5s hold + 7s body transfer. Focused benchmark/client lint and git diff-check pass. Jobs regression coverage is reported separately by its owning agent.

Explicit gzip reproduction (run from `apps/web`; output and archive paths are absolute):

```sh
export AUCTION_PIPELINE_BASELINE_REF=b0a977b96dac1f005a5bcd2ee0fb48b8fe4c8463
export AUCTION_PIPELINE_OUTPUT_DIR=/absolute/new/output
export AUCTION_PIPELINE_CURRENT_SOURCE_DIR=~/Documents/Codex/2026-11-16/new-chat/outputs/auction-result-delivery-performance/pipeline/coalesced-frozen-sources
export AUCTION_PIPELINE_LABEL=delivery-large-gzip-native1000
export AUCTION_PIPELINE_REPEATS=3 AUCTION_PIPELINE_HEALTH_MS=5 AUCTION_PIPELINE_NATIVE_MS=1000
export AUCTION_PIPELINE_LOTS_PER_EFFECT=40 AUCTION_PIPELINE_TRANSFER_BYTES_PER_SECOND=1048576
export AUCTION_PIPELINE_TRANSFER_ENCODING=gzip
node --experimental-transform-types --no-warnings --import ./tests/auction/resolve.mjs tests/auction/performance/pipeline-phase-benchmark.mjs baseline
node --experimental-transform-types --no-warnings --import ./tests/auction/resolve.mjs tests/auction/performance/pipeline-phase-benchmark.mjs current
```

For the uncompressed stress change encoding to `identity` and choose a distinct label. For 24 rows set lots per effect to `1`, transfer bytes per second to `0`, and choose a distinct label. The harness refuses an unavailable local baseline rather than fetching history.
