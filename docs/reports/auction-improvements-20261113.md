# Auction selection implementation — 2026-11-13

Base: `e3cc7e82`. Integrated uncommitted changes in the shared project. No deployment, purchases, commits or pushes.

## Implemented

- Existing durable jobs publish each completed comparison while remaining running; UI consumes partial results with job/search/full encounter identity guards. Cancellation fences late publication. Cooperative steps retain discovery/simulation scheduling phase; the 10-second step budget is not a hard worker-completion deadline.
- Existing combinations, quantity-aware equipment lots, compatibility and significance checks retained.
- Duration 30–300 seconds, AoE targets 1–8; existing presets preserved. User-selected extra scenarios (maximum three) compare measured/confirmed finalists after exhaustive traversal, each against its own baseline. No implicit average score. Primary results publish before extra work. Exact configuration/engine/profile keys persist scenario simulation results across continuation.
- Private diagnostics measure discovery, jobs queue/task, simulation transport/body/validation, native worker admission and process execution when Server-Timing is available, counters and outcomes. Missing native timing remains null. Run diagnostics are process-local; first-comparison clock starts at snapshot-context creation, after character/snapshot lookup. Job timing covers its full task. No tokens or character identity are emitted.
- Real commodity quote adapter exposes exact ladders without the display median tail; quantity-aware quote helper rejects unknown/insufficient prices. Existing installed improvements remain with retained items; no bag inventory credit is inferred.

## Explicitly blocked scope

Automatic item + gem + enchant configuration optimization is NOT delivered. Existing item/native metadata does not establish exact socket count/types, consumable-item to enchantment mapping, profession/unique enhancement restrictions or authoritative applicability. The pricing helper therefore never certifies requested enhancements; product results expose item cost and unknown full enhancement cost. The quote adapter/helper are tested foundations, not a connected automatic recommendation pipeline. Closing this requires an authoritative rule adapter and verified consumable IDs before candidate expansion and simulation. No fabricated prices or compatibility.

Tank/healer survival/healing objectives are NOT implemented. The current auction runner remains damage-specialization-only; native healer execution explicitly rejects unsupported combat models. No HPS/survival metric contract exists. UI states the DPS limitation. Supporting these goals needs validated encounter/triage/incoming-damage models, native metrics and uncertainty extraction, objective ranking and fixtures.

## Measurements

See `apps/web/tests/auction/performance/*results.json` and README for repeat samples and commands. Five repeats, medians and min–max only; no p95. Fixed synthetic delays and identical precision contracts; native/live performance and precision are unmeasured. Shared-host load changes suite runtime, so no general speedup is claimed. Concurrency stays one: worker has one active permit and bounded admission; the 1/2 client test uses a serialized timer stub, not actual two-process native execution.

## Validation

Final check results and browser evidence will be recorded after completion. Existing API ownership-cache regression is independently reproduced against HEAD Runner; see `.artifacts/logs/auction-api-head-baseline-20261113-191832.log`. The assertion is preserved.
