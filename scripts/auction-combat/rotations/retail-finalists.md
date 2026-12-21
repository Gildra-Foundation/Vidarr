# Retail independent verification

Run retail_finalists.py with a fresh private .mjs destination. Run that
observer using the same node loader, WASM and arguments as
packages/gear-core/benchmarks/retail-simc.mjs, with ten repeats and a
private trace recorded against DEV. Set GEAR_TEST_VACANT=1 only for
the paid shoulder case. The observer forces local replay and validates
every request digest and both recommendations. Full request bytes are
compared in memory, keeping the encounter, action list, precision, actor
and changes together. Identical request bytes would still require equal
engine revision, seed policy and deterministic behavior before sharing.

Separately reprice each finalist with auctionPlanCost including quantities
and check the budget. The measured domains contain only a baseline and
individual cards, all required by the completion contract. No row is
over budget. A fresh verification does not consume an authenticated
prefix of the short run. For each paid request construct a numerical
counterexample to a bound inferred solely from the screen. A finite
mean with the observed maximum error can exceed even the largest
measured DPS and beat the best possible observed gain per copper,
including a one-copper purchase. This demonstrates that the comparison
protocol alone supplies no bound. It makes no claim that the actor can
physically deliver the constructed DPS. Ties and receipt order remain
untouched. No proof permits dropping any of these rows.

| Replay | Calls / iterations | Required final rows | Duplicate requests | Paid counterexamples | Elapsed ms baseline → audit, median (range) | CPU ms | Peak KiB |
| --- | --- | ---: | ---: | ---: | --- | --- | --- |
| Neck full | 106 / 45050 | 53 | 0 | 52 | 686 (587–839) → 1148 (791–1591) | 648 → 970 | 276972 → 280592 |
| Neck quick | 105 / 6964 | 0 | 0 | 0 | 739 (701–809) → 801 (658–1541) | 698 → 716 | 196236 → 196380 |
| Vacant shoulder full | 12 / 5100 | 6 | 0 | 5 | 106 (81–202) → 165 (99–190) | 87 → 110 | 203444 → 204236 |

Five alternating pairs after two warmup replays. CPU and elapsed times
exclude combat. RSS is the running process high-water mark. No change to
service behavior. The full enhanced control against DEV also matched the
original score and recommendation digests across 79 calls, 59,250 fights,
66 gem and 11 enchant uses, including both paid alternatives.
