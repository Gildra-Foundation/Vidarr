# Backend mode verification

Implemented `enhancementMode: "equipment" | "enhanced"`. New requests select explicitly; old missing fields preserve the previous enhancement behavior. Missing values remain absent in legacy saved input and public DTOs. Goals are immutable per search: an explicit mismatching continuation is rejected before selection admission or work starts, while omitted continuation mode inherits the saved goal.

Equipment mode skips enhancement evaluation and state creation. Equipment traversal and requested scenario comparisons retain their completion barriers. Explicit enhanced mode waits for an actual terminal enhancement result. Missing verified native enhancement metadata returns terminal `unavailable`, with `searchLimited: true`, rather than a false successful enhancement or an infinite continuation. Legacy stage-optional completion remains unchanged.

The existing enhancement algorithm and its bounded candidate/configuration search are unchanged; this change does not make enhanced results exhaustive or improve retained equipped items. Native precision, mechanical cache identity, candidate enumeration and the selection save/rollback/repair barrier are unchanged. Mechanical measurements can be reused because their identity already describes the actual gear and customization, independently of the requested goal.

Verification completed:

- 7 focused mode tests: parser/result identity, completion policies, actual extracted Runner gating, pending scenarios, unavailable final durability, immutable prior publications, abort and failed-save behavior.
- 10 actual API/admission regressions passed; the opt-in benchmark was skipped. New assertions cover mode in durable work and owned form intent, same-nonce replay, changed-mode rejection, inherited continuation mode and unchanged exclusions. Existing after-rename failure repair tests remain passing.
- 13 persistence tests passed, including separate-process completed and interrupted recovery for both explicit modes, original legacy checkpoints, owner isolation, nonce identity, cursors and caches.
- Initial focused legacy enhancement/publication/policy/admission batch: 36 passed, one opt-in benchmark skipped.
- Targeted backend ESLint: zero errors/warnings; git diff whitespace check passed.

The whole-worktree typecheck found no backend errors; its single in-flight UI test fixture type error was reported to the parent for the final coordinated check. Final repository build and broader regression/browser runs are parent-owned. All test data and transports are synthetic; no live jobs, accounts, commits or deployment were used.

Reproduce from `apps/web`:

```sh
node --experimental-transform-types --no-warnings --import ./tests/auction/resolve.mjs --test tests/auction/completion/enhancement-mode.test.mjs tests/auction/performance/assembly-admission.test.mjs tests/auction/completion/persistence.test.mjs
```
