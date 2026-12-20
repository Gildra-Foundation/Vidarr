# Forever first-search checks

Reference e8c7523d34. [Pinned controls](2026-12-20-prune-controls.md) and
[certificate](../../../scripts/auction-combat/prune/certificate.md).
The two physical scorers, Rust library and market remained unchanged.
Five alternating cold pairs and five alternating prepared pairs. The
verification wrapper compares all logical calls and samples. Each result
digest covers the two winners, receipt details, costs, standard errors,
baseline, traversal and cuts. All 20 matched the same reference.

The quick 17-slot 10000-gold Fury control visited 72 baskets and scored
45 at final precision. It does not exhaust the market. Each cold run
fell from 47206 to 44174 physical fights. Preparation still did 8160
and the subsequent search fell from 39046 to 36014. Four series of 750
and one market-specific probe of 32 account for the difference. Timings
varied as other tests used the host. The repeatable work reduction is
6.42% cold and 7.77% after preparation. Do not promise the observed wall
time difference on an unloaded server.

Times in seconds median [min, max]. Click includes market loading. Wall
also includes profile setup and preparation where requested. CPU includes
child scorers. Peak is high-water child RSS in MiB. The last column counts
pairs with lower candidate values. The separately launched preparation
does not run the new neck cache. Its variance is a load control.

| Measurement | Before | After | Lower |
|---|---|---|---|
| cold click | 96.253 [79.793, 119.234] | 76.994 [75.227, 92.338] | 5 / 5 |
| cold wall | 99.256 [82.654, 122.099] | 80.196 [78.131, 95.765] | 5 / 5 |
| cold CPU | 187.059 [158.255, 219.852] | 152.714 [149.373, 176.132] | 5 / 5 |
| cold peak MiB | 418.168 [417.285, 418.418] | 418.230 [417.254, 418.652] | 2 / 5 |
| prepare click | 67.957 [65.200, 97.080] | 63.377 [60.069, 79.083] | 5 / 5 |
| prepare wall | 85.613 [82.295, 119.695] | 81.020 [79.119, 103.943] | 4 / 5 |
| prepare CPU | 164.539 [157.881, 218.706] | 154.669 [150.609, 191.787] | 4 / 5 |
| prepare peak MiB | 419.070 [417.918, 419.309] | 419.172 [418.016, 419.289] | 2 / 5 |
| prepare prep | 14.848 [14.195, 19.326] | 16.168 [14.768, 21.822] | 1 / 5 |
| prepare total | 82.805 [79.532, 116.407] | 78.146 [76.237, 100.905] | 4 / 5 |

## Real enhanced necklace control

One paired run per mode. Fees and budget are in copper. The budget of
40000 covered the two independent winners costing 33957 and 11200. Their
DPS was 421.1055747236096 and 418.8189924811926 respectively. Every
logical score, including the errors and gear order, matched. The full
run exhausted all 224 receipts and reused 85 sets of combat samples.

| Mode | Batches | Fights | Search seconds | Scorer CPU seconds |
|---|---|---|---|---|
| quick | 27 → 27 | 15550 → 13300 | 32.1811 → 30.6546 | 59.2879 → 54.9612 |
| full | 43 → 42 | 176800 → 113050 | 378.8696 → 218.522 | 714.7355 → 422.7533 |
