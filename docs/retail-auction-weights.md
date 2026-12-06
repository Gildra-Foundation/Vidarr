# Retail auction stat weights

The two existing modes share the same internal calibration. A single baseline request opts in with the worker header `X-Gildra-Auction-Weights`. An older worker ignores the header. No client-supplied SimC options are accepted.

The worker uses the actual armory, active loadout, native action list and encounter. It probes −150 and +150 points on the specialization's primary attribute and on crit, haste, mastery and versatility. The unmodified baseline keeps 100 iterations. Multi-target fights and fights over 120 seconds use 32 iterations per probe and a separate matched 32-iteration control. The normal candidate and 750-iteration finalist budgets are unchanged. Calibration times out after 12 seconds, then the original baseline path runs. A miss costs extra time. Warm searches reuse the armory and encounter keyed baseline.

The local slopes are signed, directional approximations. They saturate at the measured distance. They prioritize single items and seed combinations, including a second proposal using only measured singles and canonical order. Measured singles take priority over estimates. Full traversal retains its original domain and checkpoints. The model never confirms, discards or prices gear. Unknown stats, weapons, trinkets, procs, sets, sockets and unsupported edits remain on native evaluation. Equipment changes such as lost enchants and combined breakpoints can invalidate a local estimate. The original DPS eligibility gate still excludes healing, tank and support roles.

## Reproduction

Run from the repository root with the engine revision in `infra/simc/Dockerfile`. The Python command expects a fresh output directory. Pass a local, private worker input for the optional armory test. Never commit armory data.

```sh
python3 scripts/verify-retail-weights.py "$SIMC" "$SIMC_SOURCE/profiles" "$REPORTS"
(cd backend && GILDRA_WEIGHTS_ARMORY="$PRIVATE_INPUT" GILDRA_WEIGHTS_SIMC="$SIMC" go test ./internal/rotationlab)
(cd apps/web && GILDRA_WEIGHT_REPORTS="$REPORTS" node --experimental-transform-types --no-warnings --import ./tests/auction/resolve.mjs tests/auction/completion/retail-weights.test.mjs)
```

The native check uses level 90, build 12.1.0.69587, SimC revision 18428cd. It probes one point below, at and above the interior knots of curve 21024 on a Fire mage. It checks all 26 DPS profiles using complete MID2 gear or MID1 when MID2 is absent. Three synthetic slot choices each include the original gear and two alternative stat vectors. SimC measures all 27 combinations per profile, 60 seconds, one target. A replay checks the planner against that enumeration. Replay uses zero error to isolate the maximum sampled DPS, so it cannot certify statistical significance or represent a live market. One and two candidate budgets measure early ordering only. They exclude calibration time. There is no requirement that a bounded proposal win every comparison.

## Secondary rating combinations

The worker measures six additional profilesets with +150 on two different secondary ratings. For each pair it retains the joint DPS gain minus both individual gains. The planner sums the signed changes across slots before applying either directional slope. For simultaneous positive changes the interaction is scaled by the smaller fraction of the measured step. Overlapping pairs share the contribution of a rating. Mixed signs use the individual directional slopes. These are local estimates, with no assumed percentage cap or hard-coded preference for a class.

For eligible gear, the assembly checks an additional whole-set proposal by trying the top two choices in each slot. It freezes pair priority for subsequent continuations. When at least four replacements have positive individual scores, one additional native check omits the lowest predicted DPS gain per copper. The checkpoint accepts up to six distinct warmup sets. Exact traversal, native confirmation and pricing remain authoritative. Old worker responses without pair measurements retain the individual weights.

The standard verification command also generates +75/+75 holdouts. To exercise five targets and the separate 32-iteration control, run the following with another fresh output directory.

```sh
GILDRA_AOE_ONLY=1 python3 scripts/verify-retail-weights.py "$SIMC" "$SIMC_SOURCE/profiles" "$AOE_REPORTS"
(cd apps/web && GILDRA_WEIGHT_REPORTS="$REPORTS" GILDRA_AOE_REPORTS="$AOE_REPORTS" node --experimental-transform-types --no-warnings --import ./tests/auction/resolve.mjs tests/auction/completion/retail-weights.test.mjs)
```

The test compares the absolute difference between the predicted mean and the native holdout mean divided by baseline DPS. The 150-point check verifies reconstruction at the calibration point. Only the 75-point check measures interpolation error. Simulation noise, especially at 32 iterations, contributes to this error. Neither statistic measures the loss of a selected loadout.
