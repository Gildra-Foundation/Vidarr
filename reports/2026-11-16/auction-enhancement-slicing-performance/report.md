# Exact enhancement slicing: measured canonical-hash improvement

The candidate changes only `auctionGearEnhancementOptimizer.ts`: canonicalization reuses identical object forms and sorted key layouts within one synchronous hash operation. Nothing is cached across optimizer invocations, price updates, profile changes, retries, or native measurements. Stage behavior, configuration enumeration, quote calculation, pruning, native precision and the one-native-call continuation bound are unchanged.

The benchmark uses the actual pinned catalog and actual Stage/Optimizer source from each revision, evaluated with timing wrappers. Catalog build `12.1.0.69587`, revision `31df27791b487e7d45273a4272c77e432bd6dbdec21c6ee1bc67ffed388d7737`, contains 75 gems and 109 enchants. The two-socket ring target resolves 75 choices per socket and 18 compatible enchants. Its fixture quotes expose stock for eight ordinary gems and three enchants using two exact price levels per consumable; remaining consumables are explicitly unavailable. Quotes and DPS are deterministic synthetic fixtures. No accounts, production requests, external HTTP, or native worker process are used.

Each run completes 324 priced partial/bare/full configurations in 324 calls to the actual stage, with one synthetic native measurement per call and JSON checkpoint serialization between calls. Thus the measured time is orchestration work without native execution delay, not full auction latency or a production throughput claim.

## Paired before/after

After an initial three-repeat profile, three baseline→candidate pairs were run with the same instrumented harness. The median of the paired baseline times is **6.236s**, versus **2.887s** for the candidate, **53.7% less elapsed orchestration time**. Host scheduling, JIT and GC contribute to wall-clock variability; every observed pair improved, but the percentage is specific to this workload.

| Pair | Baseline | Candidate | Reduction |
|---|---:|---:|---:|
| 1 | 6.126s | 3.986s | 34.9% |
| 2 | 6.365s | 2.887s | 54.6% |
| 3 | 6.236s | 2.464s | 60.5% |

Baseline hashing consumed about 76% of the orchestration time. Representative paired phase medians:

| Work | Baseline | Candidate | Calls/run |
|---|---:|---:|---:|
| Optimizer canonical JSON/hash | 4.742s | 1.477s | 648 |
| Pinned catalog resolution | 71ms | 69ms | 324 |
| Exact commodity quote calculations | 13ms | 12ms | 14,794 |
| Native/config checkpoint cloning | 218ms | 205ms | 647 |
| JSON persistence clone | 226ms | 228ms | 324 |

These phase counters are nested and must not be added. The expensive repeated work was canonicalizing the same catalog records in both resolutions and configuration axes. Quote calculations and catalog resolution were substantially smaller, so no additional quote cache or preparation cache was introduced.

## Exactness and retry evidence

Across all twelve measured runs, assertions verified identical:

- complete ordered native configuration/measurement trace;
- all 324 configuration keys, positional gem/enchant IDs, consumable quantities, price levels, full totals, and price statuses;
- mean DPS, DPS error, confidence, iterations, engine and calculated uncertainty;
- measured maximum, value-confirmed and DPS-confirmed leaders;
- checkpoint input keys, final decimal cursor, traversal/simulation counts, terminal status, reasons and completeness;
- one quote request and 324 native-fixture calls/continuation turns.

Configuration/leader hashes intentionally omit only `sourceUpdatedAt`, since every isolated run supplies its own fresh timestamp. Same-price timestamp refresh, stale withdrawal and changed-ladder replay are covered separately by regression tests. Prices, quote levels and market-verification statuses are compared directly.

Four new focused regressions compare the canonical output against the former implementation without requiring Git history. They cover shared records, sparse arrays, numeric keys and `__proto__` as a data key; changes to mutable facts between calls; resuming a checkpoint produced with the old hash implementation; exact price-only replay with zero extra native calls; and retrying a failed native call without advancing or mutating the caller checkpoint. Existing exhaustive, enhancement integration and stale-publication suites exercise cancellation, more than 4096 traversal steps, partial/bare configurations, shared commodity stock, retained uniqueness limits, positional sockets, professions and live-time expiry handling.

## Reproduce

Run from the repository's `apps/web` directory with pinned baseline commit `30280ff234453a8d8f61ec9c75b14302deff7693` available locally. The benchmark refuses unavailable local history and never fetches it. The optional benchmark is not part of the automatic unit-test glob.

```sh
export AUCTION_ENHANCEMENT_BASELINE_REF=30280ff234453a8d8f61ec9c75b14302deff7693
export AUCTION_ENHANCEMENT_OUTPUT_DIR=/absolute/output/directory
export AUCTION_ENHANCEMENT_REPEATS=3
node --experimental-transform-types --no-warnings --import ./tests/auction/resolve.mjs tests/auction/performance/enhancement-slicing-benchmark.mjs baseline
node --experimental-transform-types --no-warnings --import ./tests/auction/resolve.mjs tests/auction/performance/enhancement-slicing-benchmark.mjs current
```

For paired samples, set repeats to `1` and alternate baseline/current into a distinct output directory per pair. The saved harness snapshot is `enhancement-slicing-benchmark.mjs.txt`; it must run from its repository path because imports intentionally use existing versioned modules.

Raw three-repeat results are `baseline.json` and `current.json`; paired reports are under `pairs/1`, `pairs/2`, `pairs/3`. `comparison.json` records matched fields, samples and source hashes. Frozen product sources and manifests are in `baseline/` and `candidate/`.

Baseline Optimizer SHA256: `a2eab982766a91de75740be1184a0bdafc339b0b3a95387aafe4c9655cc25e10`.

Candidate Optimizer SHA256: `f73dfe1059e09646c205c8c695464b732ed07d6305de3a2da88d076b0d251a2d`.

Stage is unchanged in both: `f2ab6dd19ed1a91025ebe0e1498eb4c116cb055c88bb2bfff79da3eb3a5c3183`.
