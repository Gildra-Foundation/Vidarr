# Exact enhanced pipeline — Runner and durable state QA

Final grouped check: **33 passed, 0 failed** (actual Runner/stage integration20, mode7, durable aggregate state6). No production account, market request or worker job was used. Final sources are hashed in `runner-source-hashes.json`.

The explicit enhanced mode now evaluates every legal equipment assignment from the exact iterator. Each equipment set advances its exact enhancement checkpoint; the checkpoint is retained until that set is exhausted. Bounded turns group up to8 stage slices within the existing10-second cooperative budget, with durable publications between slices. Equipment-only and omitted legacy mode behavior is preserved.

Durable state retains the cursor, current equipment IDs/current enhancement checkpoint and at most three global measured/value/DPS leaders. There is no retained list of every equipment set. Current stage caches are discarded after that set finishes; the enhancement optimizer separately bounds its mechanical cache. Ranking identity includes equipment facts, selected scope, budget, profile, engine, encounter and catalog revision.

Changing an existing commodity price ladder resets traversal and ranking; adding newly needed quote IDs does not invalidate unrelated old prices. Equal-price timestamp refresh preserves traversal and restamps validated leaders. Persisted price signatures detect a refresh followed by cancellation/error before the stage could acknowledge it. Stale quotes retain the current equipment assignment and fail with `market_stale` for explicit retry; they never count as a completed set or produce an automatic retry spin. Even an exhausted restored cursor must pass the iterator ordinal check.

Evidence:
- Real Runner + exact iterator + real Stage/optimizer, synthetic native transport: a third-ranked leg item combined with a trinket wins through gem synergy. All8 legal4x2 assignments (including equipped baseline) finish; winner1570DPS, total220 fixture copper. Initial bare leader remains separately measured. The extra encounter uses the exact enhanced winner; native request keys are unique across continuations.
- Actual SearchStore whitelist and disk serialization roundtrip preserve a pending assignment and native checkpoint facts; the domain resumes and unchanged completion is idempotent.
- Quote ladder, exclusion, budget, profile and item-price changes invalidate old global ranking. Stale→fresh same-ladder recovery, quote mutation followed by abort, and corrupt exhausted cursor checks pass.
- TypeScript and targeted ESLint passed before the final small ordinal guard; the final33-test run includes that guard. Root owns final whole-repository checks.

The existing bare exhaustive stage still runs first; bare/zero-enhancement configurations reuse validated effect-cache measurements with the same engine, confidence and native precision, avoiding a repeated native call. This change does not claim measured production speed. Traversal can be large, and completeness remains limited to the verified candidate/catalog data. Retained equipped gems/enchants are preserved; new enhancement choices apply to purchased replacements. Unknown metadata and stale markets remain explicit limitations, never a claim of a global optimum.
