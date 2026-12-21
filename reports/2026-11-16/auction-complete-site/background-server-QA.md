# Background full auction selection — local QA

Implemented one owner-scoped durable job for the whole full calculation. Each finished turn returns to the shared queue. The same job ID, nonce, cancellation controller, accepted exclusions, exact native precision and planner checkpoints span search and assembly. Quick requests without `runMode` retain their previous bounded behavior. This evidence uses labelled synthetic transport and no production accounts or jobs.

Validation:
- New actual-route/Jobs/background-wrapper suite: **10 passed**. Covers completion without any browser poll; disconnected initial request; nonce replay and owner exclusion; explicit and pre-acceptance cancellation; preserved exclusions; empty pool and legacy behavior; changed-profile failure; enhanced/scenario completion; owner/30-minute expiry; completed and interrupted fresh-process recovery without duplicate work or persisted tokens.
- Publication/wait/admission regression run: **38 passed, 1 opt-in benchmark skipped** (includes the original 6 background cases; not an additional 38 unique cases).
- Whole workspace TypeScript check: exit 0.
- Targeted ESLint: exit 0, no errors (existing workspace pages-directory informational message).

Reproduce from `apps/web`:
```
node --experimental-transform-types --no-warnings --import ./tests/auction/resolve.mjs --test tests/auction/completion/background.test.mjs
```

Client behavior: full/enhanced starts send `runMode: "full"`; tab navigation detaches observation without DELETE. Explicit cancel and input replacement retain cancellation barriers. A new tab discovers only the authenticated owner’s latest full job for the current character/locale. Specialization is checked before displaying a restored result; known local snapshot conflicts do not rediscover the discarded result. Restored results are labelled as saved equipment and retain stale-price handling.

Limits: a full calculation is bounded to six hours, with ten minutes per turn. Completed results/checkpoints retain the existing thirty-minute lifetime and existing bounded storage capacity. Tokens remain memory-only. After a server process restart, durable interrupted work is parked until the owner authenticates and opens it again; it does not silently restart with stored credentials. Ownership is tied to the authenticated Battle.net token as before, so changed/expired credentials can require a new calculation. Queue exclusivity is process-local and assumes the existing single web-process deployment; this is not a distributed multi-replica work queue. Browser end-to-end verification and release actions are owned by the root agent.
