# Auction selection UI verification — 17 November 2026

Private Playwright harnesses render the actual Optimizer, Result and ShoppingList components with React StrictMode, local Inter/Alegreya fonts and the repository material assets. All account, market, auction, price and DPS facts are labeled synthetic. These results do not claim authenticated production-account verification.

The checks cover EN/RU at 390 and 1440 px: initial, working, recommendation, shopping, empty, error and stale states; native disclosures, keyboard focus and reduced motion; bounded quick search, explicit continuation, recovery, ownership and cancellation; exact shopping scope, clipboard, purchased-state persistence, late responses and price checks. Additional EN/RU screenshots at 768/1280 px verify layout and overflow.

The clean-UI script found only the intentionally labeled private fixture header in each language, outside the product panel. Product recommendation screenshots were also reviewed. Partial search, incomplete data, non-significant gain, unknown full price and stale-price notes remain visible because they affect purchase decisions.

Final counts and source hashes are in summary.json. Raw reports are retained, including superseded fixture failures: old tests assumed a search must be the last POST despite automatic assembly, or that Advanced settings remain open after a profile remount. Corrected checks preserve eligible options, require exactly one owned search plus one automatic assembly, and explicitly reopen the native disclosure. Product code did not change during any final evidence run.

Reproduce from the repository root:

```sh
node apps/web/scripts/qa-auction-completion-ui.mjs --font-source-dir work/gear-planner/fonts --label guided-flow-local --grep 'ux flow:|quick/full:' --workers 2
node apps/web/scripts/qa-auction-completion-ui.mjs --font-source-dir work/gear-planner/fonts --label guided-lifecycle-local --grep 'one click finishes|cancelling an automatic|a failed automatic|a remotely cancelled|a quota rejection|cancelling the quota|restoring an already|reattaching an observed|an unknown assembly|four-fix regression: cold-tab conflict|four-fix regression: a cold-tab|four-fix regression: cold-tab cancellation|four-fix reload control: cancelling|ux layout:|repeat-audit regression: changing parameters' --workers 2
node apps/web/scripts/qa-auction-result-shopping-ui.mjs --label guided-shopping-local --workers 2
```

Use a new label for each run; harnesses refuse to overwrite evidence and verify cleanup of their own process group and loopback listener. The font bundle is local environment input; each report records its SHA-256 hashes. No account login, live job creation, commit or deployment was performed by this QA task.
