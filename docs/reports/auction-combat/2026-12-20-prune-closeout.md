# Auction combat reduction on DEV · 2026-12-20

The 20–40 second first-search target remains open. Production and master
were unchanged. This work preserves the existing search policy, including
the limits of quick mode. It makes no claim that quick search finds the
global optimum.

[Controls and revisions](2026-12-20-prune-controls.md) ·
[Forever paired measurements](2026-12-20-prune-forever.md) ·
[Retail paired measurements](2026-12-20-prune-retail.md)

## Decisions

1. [Exact inputs](../../../scripts/auction-combat/prune/equivalence.md).
   Ship the [guarded passive warrior neck mapping](../../../scripts/auction-combat/prune/certificate.md)
   on Forever (aca4534534, bef081de21). Prices, receipts, availability and
   tie-breaking remain separate. Unknown effects or dependencies fail closed.
   Retail ordered samples agreed, but a short prefix cannot establish future
   qualification. No speculative execution.
2. [Unused stats](../../../scripts/auction-combat/prune/dependencies.md).
   Keep the dependency experiment offline. Observed equality cannot exclude
   indirect consumers across profiles.
3. [Finalist stages](../../../scripts/auction-combat/prune/rounds.md).
   The statistical shortcut failed the reversal and published-card gates.
   Keep the full required samples on both engines.
4. [Calibration](../../../scripts/auction-combat/prune/calibrate.md).
   Ship [Retail overlap reuse](../../../scripts/auction-combat/prune/overlap.md)
   (0671c2acf1) within the same owner and exact input. In the overlap test
   2,500 fights fell to 1,700. No savings with already completed preparation
   or a fresh standalone request. Keep the Forever probe offline.
5. [Branch dominance](../../../scripts/auction-combat/prune/branches.md).
   Covered leaves already benefited from input sharing. Count zero additional
   fights saved. No duplicate pruning layer.

Tests include three specializations, three seeds, one and three targets,
generated counterexamples, 446 Forever service tests and Go rotationlab race
tests. The mutation checks detected all 39 injected errors across the
experiments, certificate and join logic. These checks complement the safety
conditions. They do not prove equivalence for arbitrary equipment.

## Live verification

A fresh guest request on each side of the Forever upgrade used the same
EU111 snapshot (21:03:13 UTC, 236,858 listings), Fury with vacant neck,
17 slots, quick, 10,000 gold, no prepared weights. Both visited 72 and
scored 48. The simulationFights counter went from 38,176 to 35,144.
Weight counters stayed equal. Elapsed time went from 114.908 to 89.408 s
in this one pair. Both complete recommendation objects and weights matched.

| Recommendation | Price in copper | DPS |
|---|---:|---:|
| Maximum DPS | 299999 | 421.1055747236096 |
| Gain per gold | 32298 | 417.91038513434285 |

Both DEV pages returned 200. Retail's guest planner correctly required
authentication (401). The deployed worker served real paid controls and a
foreground request during preparation in 3.523 s. Its repeat took 0.022 s
and returned the identical response. Those are calibration times. No
authenticated Retail browser run was performed.

## Rollback on DEV

* Simulation image auction-0671c2acf1b0. Under the DEV deploy-web lock,
  restore only the simulation image to wowarcana-dev-sim:auction-1595d1b4f2cd
  and run docker compose up -d --wait --no-deps simulation.
* Forever revision 8407757d2a. Under the Forever DEV deploy lock, switch
  current back to releases/c7758d4f08667cff5641ea3e5dcc3e9d852e2953 and
  activate the prior release with activate-forever-market-dev.sh using the
  pinned Python image and existing database. Keep the live queue intact.
* Check health, both auction pages, the two-CPU limits and worker requests.
  Recheck current revisions before rollback to avoid replacing later work.

## Branch integration

GitHub had ten initial branches and no open PRs at the check. The auction
commits through 8407757d2a and the three integration commits are in dev.
Only the auction services were rolled on DEV. Catalog, website, console
and infrastructure integrations are source changes in dev. No production
configuration, database or release jobs were changed on the host.

| Original tip | Disposition |
|---|---|
| c1a3f1c4a3 | master unchanged |
| e8c7523d34 | previous dev and rotation-proof, ancestor of dev |
| 3b5d01d4fa, af35b95e9c | combat-reuse and combat-tuning, ancestors of dev |
| 9d808ca0e1 | cleanup merged in 1cbc5525d0 |
| 57e20cd243 | import fixes merged in 4dbc65971e |
| 388bdc66cd | console merged in 289719ad57 |
| ebda2f7bd3 | launcher preview archived, conflicts in SimC and gear planner |
| ca2d638243 | Windows distribution branch retained |

Integration checks passed for backend go test ./..., five isolated import
cases, the PostgreSQL baseline migration and rollback test, 22 scraper
tests, web tsc, shell syntax and Compose configuration. The console merge
also wires the manual job resolver in the server and aligns the minimum
backup schema with migration 185. A separate routing mutation was caught.

Retired GitHub tips have exact archive/2026-12-20/<branch> tags. Verify
the tag SHA before deleting a branch and reject a changed tip during push.
The Windows release timer checks production every two minutes and syncs
desktop/gear-planner-windows. Its workflow publishes from that branch.
Retire it only after migrating and testing that release path. The current
exception leaves three GitHub branches. The local character UI branch has
equivalent work under later commits and conflicting old hunks. Keep its
original tip 04087375d7 under a local archive tag. Keep branches in use
by other worktrees intact.
