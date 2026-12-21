# Exact pipeline: redundant durable publication

The explicit enhanced Runner now reuses the exact snapshot already saved by the last per-slice callback. It avoids the additional final search checkpoint and job publication when no later slice changed state. The helper still revalidates freshness after the callback. If traversal advances without an update, quotes reset, or no callback ran, the final result still goes through its own durable barrier. Failed/aborted stage calls remain covered by the enclosing dirty-mark and flush.

Only `auctionGearRunner.ts` and `auctionGearExhaustiveEnhancements.ts` changed in this patch. SearchStore, native precision, per-turn ownership/profile/market validation, domain traversal and eight-slice turn bounds remain unchanged. Repeated bare planning was measured at roughly 25ms over the whole fixture and did not justify adding another cache.

## Measurement

The fixture executes actual `fullAuctionGearTask`, Jobs, Runner, discovery, planners, exact enhancement stage, SearchStore and disk persistence. Catalog/account/native/commodity transports are explicitly synthetic and local. One socketed wrist option produces 381 native requests, 49 queue turns and two legal equipment choices (keep/replace). Native response facts are 750 iterations and 95% confidence in both versions; this does not claim a change to or measurement of production worker precision.

| Operation | Before | After |
|---|---:|---:|
| Search body writes |529|481|
| Job body writes |627|579|
| Total serializations/writes |1156|1060|
| Bytes serialized, supplementary pair |35,773,709|32,561,093|
| Native requests |381|381|
| Ownership / armory checks |48 /48|48 /48|
| Fresh market reads |49|49|
| Queue turns |49|49|

This removes 96 full-body writes (8.30%) and 3,212,616 serialized bytes (8.98%). Every native request, final priced leader and completed equipment count is compared before/after.

Three alternating pairs using actual local disk have wall-clock medians 6.816s before and 6.968s after (+2.2%). Per-run search-write time ranges 2.283–3.929s. **Total latency improvement is inconclusive; no live speedup is claimed.** A supplementary instrumentation pair measured serialization CPU 364.5→310.8ms and wall 8.322→6.639s; this single pair does not supersede the noisier alternating result.

`paired.json`/`paired.log` are the main three pairs; `serialization-pair.json` includes exact shared-module hashes and actual V8 serialization bytes/time. Earlier `preliminary-extra-observer-touches.*` records contain an observer-only search touch after each publication; retained for transparency, excluded from final timing. `baseline.json` is an earlier single preliminary observation.

## Reproduce

From the repository root:

```sh
AUCTION_EXACT_BASELINE_REF=30280ff234453a8d8f61ec9c75b14302deff7693 AUCTION_EXACT_OUTPUT=/tmp/exact-pipeline.json node --experimental-transform-types --no-warnings --import ./apps/web/tests/auction/resolve.mjs apps/web/tests/auction/performance/exact-pipeline-benchmark.mjs
node --experimental-transform-types --no-warnings --import ./apps/web/tests/auction/resolve.mjs --test apps/web/tests/auction/performance/exact-pipeline.test.mjs
```

The benchmark never fetches Git history and refuses an existing GILDRA_AUCTION_STATE_DIR. Each run uses a temporary directory that it removes. No production traffic or worker request was made.

## Regression evidence

Focused existing integration/modes/state/publication coverage: 36/36 pass in `focused.tap`. Four new actual full-pipeline cases cover complete durable recovery state, a failed write after a native enhancement, cancellation immediately after a saved enhancement, and changed-profile rejection before the next turn's simulation. Final results in `regressions.tap`. The first focused run had one fixture assertion expecting an unexhausted equipment cursor while the final selected equipment set was legitimately still processing enhancements; it was corrected to assert the selected current set and incomplete enhancement result. ESLint output is in `eslint.log`.
