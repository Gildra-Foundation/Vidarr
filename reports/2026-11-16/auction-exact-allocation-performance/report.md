# Exact auction lot allocation optimization

The allocator retains the full option domain, exact minimum cost, stable ID tie breaking, physical-lot quantity rules, budget checks and cooperative cancellation. It indexes lots once by connected slot component and selects directly for independent single-slot components. Overlapping ring/weapon components still use the original exact subset DP.

Five paired samples, 250 complete allocations per sample, after warmup; lower is better. All outputs matched the frozen original implementation.

| Synthetic fixture | Before median | After median | Time reduction | DP Map copies per allocation |
| --- | ---: | ---: | ---: | ---: |
| 16 slots / 640 lots / 640 option rows / independent | 303.46 ms | 56.74 ms | 81.3% | 640 → 0 |
| 16 slots / 560 lots / 640 option rows / shared rings+weapons | 306.60 ms | 118.45 ms | 61.4% | 560 → 80 |
| 16 slots / 28 lots / 32 option rows / shared rings+weapons | 17.76 ms | 7.59 ms | 57.2% | 28 → 4 |

Validation: 720 randomized before/after comparisons of full returned purchases, 100 independent exhaustive assignment checks, 16-slot high-volume fixtures, price/quantity/variant mismatch and unsafe-cost errors, exact-budget boundaries, stable duplicate aliases, and cancellation before work and at a yield. All 14 focused allocator/planner checks passed, including exhaustive negative-single synergy, ring stacks, repricing, exclusions and continuation. Optional benchmark also passed; TypeScript and targeted ESLint passed.

The figures measure this allocator only, on synthetic data and a shared local host. They do not establish live auction latency or native simulation speed. Individual sample ranges are retained in [benchmark.json](benchmark.json). The large cases contain 40 physical lots per selected effect; the smaller case contains two. No simulation settings, worker concurrency or search bounds changed.

Reproduce from the repository root:

```sh
AUCTION_EFFECT_ALLOCATION_BENCHMARK=1 node --experimental-transform-types --no-warnings --import ./apps/web/tests/auction/resolve.mjs --test apps/web/tests/auction/performance/effect-allocation.test.mjs
```
