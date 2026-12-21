# Gear planner implementation — 2026-11-16

Base: origin/master f0ebcdcf3. User approved implementation of six reviewed improvements with Astra/Sol subagents. Existing tasks/plan.md and tasks/todo.md belong to another unfinished project and are preserved. This isolated work log is the checklist for this request.

## Boundaries
No commit, push, deployment or production changes. Reuse UI materials and preserve RU/EN, accessibility and verified data. Never fabricate reward levels, market availability or profile ownership. Tests may use clearly isolated fixtures only.

## Work packages and acceptance
- [x] 1. Single recommended result (Sol High): one selected loadout drives full cost, remaining budget, gain and purchases. Partial/unpriced/insignificant outcomes are labelled honestly. Alternatives remain available. Tests: selection and cost consistency, mobile/desktop RU/EN.
- [x] 2. Visible objective (Sol High): show value vs maximum DPS beside primary settings, persist existing objective and invalidate results correctly. Explain choices briefly; do not claim a simultaneous second optimum without calculating it. Tests: objective switching and recovery.
- [x] 3. Coverage states (Sol High): distinguish exhaustive no-upgrade, limited search and unresolved reward variants. Existing recommendations remain visible alongside coverage limits. Tests: complete/partial/unverified/zero simulation results.
- [x] 4. Farm recovery (Astra XHigh): preserve server work on navigation/network disconnect, discover/reconnect owned work, explicit cancellation only, scope results to character/profile/locale/settings. Tests: retry, cancellation races, expiry, owner isolation and changed profile.
- [ ] 5. PARTIAL — verified settings/context selection delivered; exact endgame reward rank evidence unavailable. See farm-data-limitations.md. Difficulty/key support (Astra XHigh): inspect verified rewards and generation contracts first. Add validated difficulty/key selection through API/planner/UI only using exact verified variants. Unsupported coverage must stay explicit. Tests: difficulty/context mappings, key validation, exact bonus IDs, unsupported coverage.
- [x] 6. Shopping list (Astra High): coherent list for chosen recommendation, copy names, persisted purchased state scoped to exact variant/character, remaining totals, owned market revalidation. Never replace a vanished lot silently. Tests: partial purchase, duplicate items, stale prices, exact variants.

## Execution and ownership
Wave A: agent auction owns packages 1/2 and auction UI; agent farm-recovery owns jobs/API and recovery UI; agent farm-content investigates package 5 and implements data/planner changes. Root owns package 3 helper and integration coordination. After first delivery: package 6 sequentially in auction UI; independent review and test remediation. Shared file edits must be explicitly coordinated.

## Verification gates
- [x] Focused existing suites plus meaningful regression tests pass: npm run test:gear-planner (17 suites).
- [x] Typecheck, targeted lint (0 errors, 2 pre-existing effect warnings), Valyro passed.
- [x] Production build completed (API DNS warnings in isolated environment); isolated browser matrices RU/EN390/1440 cover focus/reduced motion and genuine components.
- [x] Independent Astra review completed. Fixed stale409 adoption, missing-nonce fallback, objective bias and price context ambiguity.
- [x] Final diff reviewed; delivery report and exact data/process-local recovery limitations documented.
