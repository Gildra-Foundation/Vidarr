# Auction item, gem and enchant integration — 2026-11-13

The prior blanket 403 blocker was incomplete. Read-only access to the existing catalog supplied actual DB2 rows for the same build as the pinned SimulationCraft engine. The checkout now contains a supported-subset configuration search connected to assembly, exact commodity quote ladders, native customization and scenario comparisons. This is a bounded heuristic, not a globally optimal full-equipment solver.

## Data and configuration

The catalog is built from original row chains with artifact references and a deterministic revision. See `apps/web/data/wow/auction-enhancements/README.md`. Ranked consumable mappings additionally come from build 12.1.5.70783 and are admitted only when their application chains match the pinned native effects in 12.1.0.69587. This does not reconstruct or prove the absent historical mapping table. Purchased enchant item IDs and installed enchant IDs are distinct; gems use their actual item IDs. Compatibility includes slot/class/subclass masks, item and character level, ordinary prismatic sockets, unique-equipped and shared category counts. Unknown professions, special sockets, conditions and missing mappings fail closed.

Native metadata v2 exports resolved socket positions/bonus and profession requirements. Legacy v1 continues to support bare-item comparison, but does not certify enhancement compatibility. Zero socket placeholders preserve native socket positions. The Go request validator and patch were extended accordingly; the native binary was not deployed.

## Search and prices

Assembly passes at most two distinct measured equipment finalists into the enhancement stage. If there is no winning bare set, up to two measured single replacements can still be considered: adding their improvements may recover DPS lost when replacing an enchanted item. Every purchasable socket and applicable enchant must be filled before a configuration qualifies. Each finalist is capped at 12 new native measurements, with bounded traversal and resumable state; at most one new enhancement measurement is requested per invocation by default.

Equipment lots retain the existing whole-lot procurement and quantity checks. Enhancements are aggregated across the entire chosen set and quoted against actual per-item quantity ladders. The total is equipment plus consumed gems plus consumed enchants; unknown prices/insufficient stock are not zero. Retained equipment and its installed enhancements cost no new gold, remain unchanged and consume uniqueness/category limits. Inventory/bag ownership is not inferred, and replaced enhancements are not credited or reused.

Commodity quotes are refreshed separately from equipment quotes, expire from local reuse after 60 seconds and retain source timestamps. Changes to quotes/budget/rules invalidate enumeration checkpoints. Exact mechanical simulation results can be reused after repricing, but an old price cannot certify a new purchase. Scenario and engine identity, equipment variants, installed configuration and metadata distinguish cached simulations. Cancellation is checked before publishing state; existing background job ownership and generation fencing remain in force.

## User flow

The assembly result publishes enhancement-stage progress and keeps continuation active until that bounded stage finishes. Recommendations include exact purchased items, assigned improvements, component prices, total, DPS difference and statistical uncertainty. Selected extra scenarios use the customized configuration with an independently computed baseline. Search limitations and missing cost evidence remain explicit; DPS does not become a survival or healing metric.

## Review and validation

Independent review reproduced a starvation bug with the real catalog: an unavailable first gem blocked all useful choices before the traversal cap. Availability-aware ordering and constraint pruning now find the feasible configuration on the first visit. Diversified seeds try alternative gems and later slots within the same 12-measurement cap. The best statistically confirmed improvement is preserved independently of higher noisy means. Review also fixed informational reasons incorrectly causing `unavailable`, the too-small commodity ID projection, filtering unsupported fallback candidates after the finalist cap, cancellation of commodity waiters, and expiry of prices during subsequent scenario work.

The shared commodity fetch remains bounded and deduplicated; cancelling a caller releases that caller immediately without aborting other consumers. Recommendations are checked for commodity freshness after the second finalist and at each scenario publication. The exact commodity projection is bounded at 512 IDs and uses one shared regional snapshot, not hundreds of requests.

Initial integrated regression run passed 59/60 suites; durable recovery exceeded its 180-second wrapper deadline under concurrent build/lint/browser load. An isolated rerun passed all 15 durable recovery tests in 58.5 seconds without changing assertions or deadlines. A focused run during catalog regeneration rejected ranked mappings while the new proof guard and snapshot were temporarily out of sync; a stable final rerun is required below. Test HTTP/metadata fixtures are synthetic even where the source catalog is real; they are not live character measurements.

## Measurements and their limits

Historical scheduling measurements from the earlier implementation remain in `apps/web/tests/auction/performance/`. Five repetitions of the same synthetic 20ms/200ms comparison boundary measured first publication at median 269.9ms (222.5–282.0) before versus 28.0ms (22.8–71.9) after. A separate cold-process fixture suite measured 9738ms (7066–10685) versus 6927ms (6519–9477), including its warm-cache assertions. These are measurements of the earlier recorded Runner hash, not a fresh benchmark of the final enhancement implementation. They establish earlier publication behavior, not faster native computation. No p95 is reported for five samples.

For the enhancement review reproducer, the old traversal visited its 4096 cap without a native call when the first gem lacked a quote. The corrected traversal finds the compatible priced set in its first visit. These are deterministic search counts with synthetic prices, not wall-clock speedup on a live character.

## Operational boundary

The running local worker previously rejected the current native-APL request and omitted required DPS mean fields on its legacy request. Its concurrency experiment also produced a 503 at two concurrent requests. Sequential native execution remains the default; no new throughput claim is made. Deploying the compatible backend/native metadata patch requires a separate user instruction. No commits, pushes, deployment, production service restarts or purchases were performed.
