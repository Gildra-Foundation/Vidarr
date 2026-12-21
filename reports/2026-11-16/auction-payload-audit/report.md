# Remaining auction payload audit

No tracked product files were edited. Recommendation: defer a new transport protocol for this pass; finish the narrow redundant-checkpoint-save fix. The remaining payload duplication is measurable, but gzip and browser CPU evidence make its benefit smaller than raw JSON sizes suggest.

The saved response bodies were generated offline by the actual current Runner using the existing priority-feedback fixture: 24 mechanical effects, 40 lots each, 960 result rows, and 25 synthetic native calls. The data is entirely synthetic and does not represent an account or production market. Chromium used 20 warmups plus 100 measured iterations per body. No CPU throttling was applied.

| Actual DTO | Raw JSON bytes | gzip bytes | JSON.parse median / p95 | Actual recommendation grouping median / p95 |
|---|---:|---:|---:|---:|
| Search, 960 rows | 866,725 | 10,986 | 2.5 / 4.9 ms | 0.9 / 1.8 ms |
| Assembly + updated search, 960 rows | 869,979 | 11,260 | 2.5 / 4.9 ms | 0.9 / 1.7 ms |

This measures decoding and the actual pure grouping function in Chromium, not a React commit or DOM paint. The actual component displays at most three recommendations per slot; this fixture produces one slot group. Excluded rows are mounted only while their disclosure is open, initially capped at 20. The 960 response rows therefore do not imply 960 mounted suggestion rows. A future mobile React profile could still reveal costs not measured here.

The earlier whole-process benchmark found four identical-result running→completed retransmissions in full search: 2,362,296 uncompressed bytes in an 8,202,997-byte response flow. Under configured gzip modeling the entire final 960-row full flow was only 118,855 bytes. Source, timing, duplicate hashes and raw traces are retained in ../auction-result-delivery-performance/pipeline/final-report.md and stress-comparison.json. These are controlled fixtures, not production latency claims.

## One bounded future optimization

If payload work is revisited, implement exact reuse of an already received immutable result, with a separate opaque result revision. A matching owned `afterResult` token may receive current status/progress/revision plus `resultUnchanged:true`; the browser restores the exact previous result object. A new publication must always invalidate its result token unless exact serialized-content equality is established. This can remove duplicate JSON parsing and keep the existing React search/assembly object stable across status-only updates.

Reference equality alone is unsafe and insufficient:

- `publicAuctionResult` creates a new outer wrapper for publication and again for the final search return, so identical search JSON often has a different reference.
- Published metadata shares `context.publicMarket`; Runner currently mutates `context.publicMarket.discoveredSnapshotId` in place. A retained reference can therefore hide a nested content change unless the server owns immutable snapshots or computes authoritative content identity.
- Existing result updates also carry market validation, coverage, prices, selection and encounter intent. None may be discarded merely because item IDs or DPS match.

The complexity cost includes server content identity/snapshot ownership, result-less response validation, recovery with no in-memory base result, mixed-version fallback and preservation of cancellation/generation fences. The present 2.5 ms parse / 0.9 ms grouping cost does not justify adding all of that alongside a narrower server fix.

## Regression and benchmark plan if implemented later

1. Assert a status-only terminal/5s keepalive response reuses the exact previous object and does not reapply search/assembly state. Assert changed price, market validation, coverage, objective, scenario, exclusion effect and a nested mutation invalidate reuse.
2. Cover unknown/malformed/mismatched token, missing base object, wrong job/scope, restart/hydration, durable publication failure, lost response, timeout, external abort, cancellation and mixed old/new server/client. Recovery without a base object requests a full result. Legacy responses remain full snapshots.
3. Reuse the actual Client→Jobs→Runner benchmark against pinned PR12 sources, three repeats per quick/full workload, both 24 and 960 rows, gzip and uncompressed byte-dependent transfer. Compare total GETs, encoded/raw bytes, duplicate hashes, first candidate and terminal delivery tails, parse totals and exact result/precision equality. Do not headline only the raw-byte reduction.
4. Profile actual React commits in the isolated EN/RU 390/1440 harness with repeated status-only updates, exclusions, changing prices and final assembly. Preserve all visible suggestions, shopping state, focus and staleness behavior.

Run the saved CPU micro-audit with:

```sh
node --experimental-transform-types --no-warnings ~/Documents/Codex/2026-11-16/new-chat/outputs/auction-payload-audit/reproduce-parse.mjs
```

Set `AUCTION_AUDIT_REPO` if the repository moves. Raw samples are in audit.json; saved actual fixture response bodies are search-body.json and assembly-body.json.
