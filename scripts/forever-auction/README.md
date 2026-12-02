# Forever auction selection

The scorer ranks affordable purchases by maximum DPS and positive DPS gain per gold relative to the player's equipped gear. The initial inventory in coverage.json records the two upstream revisions, game stat indices, derived stat indices, engine input keys and available profiles. An entry records a calibration obligation. Measured weights belong to a profile, encounter and engine revision.

Regenerate the inventory from the two Git checkouts and run the regression suite.

```sh
python3 scripts/forever-auction/inventory.py "$FOREVERSIMS_CHECKOUT" "$WOWSIMS_CHECKOUT" --check
python3 -m unittest discover -s scripts/forever-auction -v
```

## Acceptance criteria

1. Cover all nine playable classes, their damage profiles, every market stat and the eligible equipment slots. Record the applicability of each stat, including derived/display-only values, and resolve unsupported combat mechanics explicitly.
2. Measure marginal DPS using paired fights on independent gear profiles and multiple step sizes. Keep units, sampled deltas, seeds, confidence intervals, enchant/set effects and engine versions. Verify hand, weapon-type and slot interactions by moving the same stat with the rest of the combat configuration fixed. Exercise hit caps and stat trades.
3. For each class, compare both recommendations against direct simulation of every affordable basket on bounded market sets and held-out seeds. Check receipts, inventory, unique items, two-handed weapons, prices, cost and gains. Reuse an exact result only with a combat equivalence proof. Estimated weights determine when candidates run. Record fights, wall time and time to the first recommendations.
4. After the cross-class formula is verified, connect real auctions, player profiles, shared budget and both recommendations to the dev website. Verify the complete browser flow, progress, unsupported or expired input, restarts and the final receipts.
5. Publish each tested increment under the owner's GitHub attribution and deploy its commit to the dev environment. Verify the deployed revision and the applicable behavior. The final gate requires dev browser results for every class and a reproducible accuracy and performance report.
