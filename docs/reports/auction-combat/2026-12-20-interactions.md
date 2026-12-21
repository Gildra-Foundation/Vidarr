# Rating interactions and uncertainty

Experiments on the [pinned engines](2026-12-20-tuning.md), outside serving code. In each game, Fury, Fire and Shadow used a fresh 48-point stratified calibration on seed 6401139 (100 iterations each). We reserved 12 points for the interval. A separate 9-point haste sweep counted executions. Retail uses damage actions from the detailed SimC report, which can include passive effects. Forever uses non-passive spell IDs from full reports and checks that every DPS sample matches its auction scorer. The grid for training and held-out comparisons contains raw rating changes only.

Per specialization the Retail probes require 4 batches of 13 profiles including baseline and 9 individual reports, 6100 fights. Forever uses 49 auction requests plus 9 full reports and 9 corresponding verification calls, 6700 fights. These costs are additional to the existing model, even though its weights and curve data may be available at click time. The 750-fight validation probes are separate.

The held-out data comprises two disjoint 36-point grids per spec, seeds 8194347 and 9168551. Use retail_response.py or forever_response.py with and without --mirrored. Run cast_grid.py on the same builds, compiling the separate casts.go.txt probe from the pinned Forever source with with_db. Give interaction_trial.py three directories containing the six JSON files each for training, first test and second test. All test prices are fixed positive synthetic costs for sensitivity analysis. The paid market controls are separate.

The Retail reference uses buffed level-90 rating origins, the existing piecewise diminishing returns, signed pair residuals on Fire and Shadow, and curves on Fury. Forever uses its original corner and marginal curve fit across the validated hit ranges. Experimental corrections are added to the prediction. They have no authority over combat eligibility.

* Triple fits regularized products of three normalized stat deltas plus slope changes where a recurring ability crosses an integer average number of executions. Those changes are observed signals and may reflect noise. In Retail they appeared in all eight intervals. This weak specificity makes the threshold unsuitable as a hard cap.
* Local averages residuals of the seven nearest calibration points with an extra distance penalty for crossing a detected threshold.
* The interval uses the 90% split conformal rank on absolute residuals. The small calibration sample yields its largest residual. Different seeds, fight counts and grids invalidate any assumption of guaranteed coverage. The offline replay retains candidates whose upper endpoint could still win either objective against the lower endpoints. No candidate is removed by either model on the website.

## Independent accuracy

Each cell gives median absolute DPS error, inversion count and wrong gain signs. There are 630 unordered pairs per 36-point set. The last two columns list leader misses by raw prediction, in the order reference / triple / local. A dot marks success for that objective.

| Game and spec | Seed | Reference | Triple | Local | DPS misses | Value misses |
|---|---:|---|---|---|---|---|
| forever warrior-fury | 1 | 12.48 / 26 / 0 | 4.79 / 27 / 0 | 3.26 / 19 / 0 | miss / . / miss | . / . / . |
| forever warrior-fury | 2 | 14.10 / 33 / 0 | 7.94 / 46 / 0 | 4.96 / 18 / 0 | . / miss / . | . / . / . |
| forever mage-fire | 1 | 8.37 / 23 / 0 | 7.39 / 24 / 0 | 7.60 / 31 / 0 | . / . / . | . / . / . |
| forever mage-fire | 2 | 8.70 / 32 / 0 | 7.87 / 33 / 0 | 7.35 / 44 / 0 | miss / miss / miss | . / . / . |
| forever priest-shadow | 1 | 6.17 / 33 / 0 | 5.45 / 57 / 0 | 3.99 / 28 / 0 | . / miss / . | . / . / . |
| forever priest-shadow | 2 | 8.97 / 31 / 0 | 3.62 / 58 / 0 | 2.70 / 32 / 0 | . / . / . | miss / miss / . |
| retail Warrior_Fury | 1 | 1787.55 / 16 / 3 | 2485.90 / 32 / 3 | 1385.49 / 10 / 2 | . / miss / . | miss / miss / miss |
| retail Warrior_Fury | 2 | 2933.97 / 28 / 2 | 2354.48 / 34 / 3 | 1899.20 / 8 / 3 | . / . / . | . / . / . |
| retail Mage_Fire | 1 | 1086.79 / 27 / 3 | 1664.19 / 36 / 2 | 992.14 / 26 / 3 | . / miss / . | . / . / . |
| retail Mage_Fire | 2 | 1184.16 / 45 / 2 | 1848.10 / 57 / 2 | 1397.04 / 40 / 2 | . / . / . | . / miss / miss |
| retail Priest_Shadow | 1 | 225.88 / 6 / 0 | 394.87 / 4 / 1 | 577.45 / 3 / 1 | . / . / . | . / . / . |
| retail Priest_Shadow | 2 | 430.23 / 14 / 0 | 385.15 / 20 / 1 | 495.03 / 11 / 1 | . / . / . | . / . / . |

Both methods failed the per-spec 10% gate with no regression in either metric and no new leader misses. After uncertainty replay, the original price schedules recovered both leaders in all 24 sets. Each method then faced 100 seeded price permutations per set. Triple lost a leader once on Retail Fire, local once on Forever Fire. This alone rules out either as a proof of elimination.

## Five alternating timing pairs

Times measure fitting the correction and forecasting all six held-out grids in Python with measurements already available. No engine requests or fights occur during this stage. CPU is the median process time. Peak RSS is cumulative within the trial process. These are diagnostic costs, and are not estimates of native kernel performance. Coverage and overlap are totals over 216 observations per game.

| Game / model | Reference ms [range] | Model ms [range] | CPU ms old / new | KiB | Covered | Kept |
|---|---:|---:|---:|---:|---:|---:|
| forever triple | 6.33 [4.18,7.83] | 16.96 [15.45,26.13] | 6.35 / 16.99 | 26048 | 155 | 66 |
| retail triple | 4.00 [3.65,7.42] | 30.70 [25.20,37.92] | 4.02 / 30.73 | 26312 | 212 | 90 |
| forever local | 4.74 [4.06,5.30] | 62.26 [55.46,83.42] | 4.76 / 62.30 | 26576 | 149 | 38 |
| retail local | 4.46 [4.18,6.21] | 59.40 [56.43,98.20] | 4.48 / 59.43 | 26576 | 210 | 34 |

The regression suite checks independent sampling, signed cross terms, changing cast counts, near ties, both objectives, invalid radii, caps and plateaus. All nine targeted mutations were detected after adding independent column and nonfinite radius checks. Generated interval tests cover 150 random price and gain vectors conditional on every error being inside the given radius. The live experiments show why that condition cannot be assumed.
