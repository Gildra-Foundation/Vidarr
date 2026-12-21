# Auction discovery loading benchmark

Controlled offline measurements of the actual discovery, catalog repository, reference parser/cache and variant resolver code. Only transport dependencies are replaced. These numbers measure discovery, not end-to-end UI latency or production network performance. Three alternating before/after pairs; medians below.

| Measurement | Before | After | Reduction |
|---|---:|---:|---:|
| First candidates | 769.0 ms | 528.5 ms | 31.3% |
| Full discovery | 2044.6 ms | 1783.1 ms | 12.8% |
| Eight references, uneven response times | 161.8 ms | 90.1 ms | 44.3% |

Discovery fixture: 4,603 market item IDs, 376 compatible gear items and 752 exact options. Controlled waits: catalog page 30 ms, detail/reference 3 ms, native metadata stub 5 ms. All 752 full option objects and coverage values compare exactly equal. Both versions issue 47 catalog, 376 detail, 376 reference and 95 native metadata requests, with catalog/reference concurrency bounded at four. Every first result arrives during the first continuation.

The catalog summary chunk changes from 500 to 800 IDs. The existing repository still sends at most 100 IDs per request and runs at most four requests concurrently. Each chunk takes at most two request waves; 4,603 IDs therefore use 12 waves instead of 19, without increasing request count or changing the domain. Cancellation advances the cursor only after a complete chunk succeeds.

The reference loader replaces fixed groups of four with four rolling workers. The separate eight-item fixture assigns 80 ms to items 1 and 5 and 8 ms to the others. It preserves all exact reference values, eight requests, the four-request bound, cache keys, authorization, freshness, body limits and 15-minute TTL. With uniform response times, the full-discovery reference stage shows no meaningful improvement; the gain addresses uneven latency. First failure aborts and drains siblings before rejecting; no additional queued item starts. External cancellation is isolated to the caller.

Optional private timing hooks cover catalog, details, references and variants. They do not change requests or expose identifiers.

A proposed metadata batch increase was rejected: the existing eight-item detail batches meant no native request reduction, while reference work grew. No native batch, simulator input, sample count, price rule or search restriction changes are included.

Validation: 13 focused tests pass, including equality, stage hooks, cancellation, failure draining, independent callers, 404 cache and exact TTL expiry. Existing variant and discovery scripts pass. The discovery script retains a multi-turn boundary case using 10,002 IDs, since 6,002 now fit one turn.

## Reproduce

Use Node 22 and the updated repository. Extract `reproduce.tar.gz` into the repository root; it contains the before snapshots and scripts under `work/auction-loading-benchmark`. From that root:

```sh
node --experimental-strip-types --no-warnings --import ./apps/web/tests/auction/resolve.mjs work/auction-loading-benchmark/benchmark.mjs
node --experimental-strip-types --no-warnings --import ./apps/web/tests/auction/resolve.mjs work/auction-loading-benchmark/reference-pool.mjs
```

No credentials, network calls, production state, or native jobs are used. Full recorded samples are in `results.json` and `reference-results.json`.
