# Independent full discovery verification

Both traversals start with the full saved market: 18,480 purchasable raw lots, 500g budget, 1,876 affordable item IDs (6,658 lots). Profile context is the saved level 90 Fury warrior; no account job or DPS simulation was submitted.

Baseline discovery source is unmodified commit 30280ff234453a8d8f61ec9c75b14302deff7693. Current discovery uses the new inventoryType slot mapping. The actual repository lookup/detail functions also execute; only transport returns captured public catalog/item-reference data. Metadata uses the real local worker at 58991, exclusively after the other agent's timed native run.

| Selected slot | Exact options before/after | Detail requests before→after | Metadata requests before→after | Warm traversal before→after |
|---|---:|---:|---:|---:|
| Shoulder |6 /6|1850→511|12→8|2.850→1.588s|
| Finger1 |158 /158|1850→519|48→21|8.642→4.426s|

These are one local pair per slot with saved catalog/reference transport and real native metadata, not production HTTP latency or DPS timing. Full option objects (not just IDs), verified reference sets and rejected reference sets match exactly. Both sets also match the independently prepared fixtures. The loop reaches discoveryComplete=true; dataComplete remains false because nine catalog item IDs are unmatched. Current eligibilityUnverifiedItems drops 16→0 because the excluded sixteen items are exclusively HEAD/FEET; public IDs/types are in parity.json.

The initial capture fetched 1,690 missing public detail records (bounded four concurrent GETs) plus seven summary GETs. That capture waited for worker ownership; its 148s wall time and variants time include that wait and are **not** a performance result. It is retained as capture-SHOULDER-includes-wait.*. Warm before/after runs make zero public GETs and retain the original complete market domain.

Files:
- before/after-SHOULDER.json and before/after-FINGER_1.json: counts, timings, coverage, full options,source/market hashes.
- Corresponding .metadata.json: actual metadata request/result trace, replayable by variant key.
- Corresponding .v8: actual completed discovery state.
- parity.json: asserted full-option/reference parity and independent prepared-fixture parity.
- run.mjs: reproducible source/transport harness. Use DISCOVERY_VERSION=before|after, DISCOVERY_SLOT=SHOULDER|FINGER_1, DISCOVERY_OFFLINE=1, ROTATION_WORKER_URL=http://127.0.0.1:58991 with the repository auction resolve loader. Coordinate exclusive metadata worker ownership before running.

No production or product-code changes were made for this verification.
