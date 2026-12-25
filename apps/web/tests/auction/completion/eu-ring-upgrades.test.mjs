import test from "node:test";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { readMarket } from "../../../scripts/replay-auction-region.mjs";
import { quoteUpgrades, upgradePlan } from "../../../scripts/replay-auction-ring-upgrades.mjs";
const dir = fileURLToPath(new URL("./fixtures/eu-20261225-0022", import.meta.url));
const region = readMarket(dir);
const plans = [251, 72].map((spec) => upgradePlan(region, spec, dir));
test("EU hosts share commodity depth and fail on insufficient stock", () => {
  const host = { items: [["gem", 115803]] },
    hosts = [host, host];
  const [sale] = quoteUpgrades(
    {
      115803: {
        ladder: [
          [100, 1],
          [200, 1],
        ],
      },
    },
    hosts,
  );
  assert.equal(sale.quantity, 2);
  assert.equal(sale.quotedCopper, 300);
  assert.equal(quoteUpgrades({ 115803: { ladder: [[100, 1]] } }, hosts), null);
});
test("every physical EU offer has a disposition and the legal receipts replay on both profiles", () => {
  assert.notEqual(plans[0].input.sha256, plans[1].input.sha256);
  for (const { input, counts, markets } of plans) {
    assert.deepEqual(counts, {
      admitted: 607,
      reference_mismatch: 312,
      effects_unverified: 50,
      race_restricted: 3,
    });
    assert.deepEqual(
      markets.map((m) => [m.realm, m.rows.length]),
      [
        [1925, 148],
        [1403, 92],
      ],
    );
    assert.equal(input.variants.length, 13);
    assert.equal(Object.keys(input.cases).length, 241);
    assert.equal(Object.values(input.cases).filter((hs) => hs.some((h) => h?.items.length)).length, 190);
  }
});
import {
  checkSwaps,
  distinctReceipts,
  loadScores,
  trial,
  finishUpgrades,
} from "../../../scripts/replay-auction-upgrade-combat.mjs";
test("self mirrors survive and unequal simulator errors invalidate the paired comparison", () => {
  const self = { key: "a+a", cost: 50, auctions: [5, 6] };
  assert.deepEqual(distinctReceipts([self]), [self]);
  assert.throws(() => distinctReceipts([{ ...self, key: "a+b" }]));
  assert.equal(
    checkSwaps(
      new Map([
        ["a+b", { dps: 1, dpsError: 0 }],
        ["b+a", { dps: 1, dpsError: 1 }],
      ]),
    ).unequal,
    1,
  );
});
test("compare all budget prefixes and recheck final purchases on a third seed", () => {
  for (const plan of plans) {
    const frost = plan.input.spec === 251;
    const { swaps, ranking, error } = trial(plan, dir);
    assert.deepEqual([error.n, error.above], [120, frost ? 36 : 23]);
    assert.deepEqual(swaps, Array(2).fill({ tested: 120, unequal: 0, maxDelta: 0 }));
    assert.equal(ranking.checked, frost ? 72 : 118);
    const confirmed = loadScores(dir, plan.input, "confirm", ranking.keys);
    const results = finishUpgrades(ranking, confirmed);
    assert.deepEqual(
      results.map((r) => [r.receipts, r.thresholds, r.legacyHits, r.productionHits, r.direct, r.guarded, r.band]),
      frost
        ? [
            [74, 22, 18, 22, 22, 22, 27],
            [46, 38, 18, 19, 19, 38, 44],
          ]
        : [
            [74, 22, 18, 19, 20, 22, 71],
            [46, 38, 38, 38, 38, 38, 46],
          ],
    );
    for (const r of results) {
      assert.ok(r.guardedMatch && !r.productionMatch && !r.directMatch && !r.reference.clear);
      assert.equal(r.loss, 0);
      assert.equal(r.union.clear, false);
      assert.equal(r.gapToUnion.production === 0, !frost || r.realm === 1403);
      assert.ok(r.gapToUnion.production < 0.108);
      assert.equal(r.gapToUnion.guarded, r.gapToUnion.reference);
    }
    assert.deepEqual(
      results.map((r) => r.reference.cost),
      [frost ? 235200 : 402700, 692600],
    );
    assert.throws(() => loadScores(dir, { ...plan.input, sha256: "drift" }, "screen"));
  }
});

import { replayFinalists } from "../../../scripts/replay-auction-ring-decisions.mjs";
test("historical finalists pass adaptive SimC refinement and a fresh stock check without manufacturing a winner", async () => {
  for (const plan of plans) {
    const decisions = await replayFinalists(region, plan, dir);
    assert.equal(decisions.length, 6);
    for (const d of decisions) {
      assert.equal(d.checked, d.confirmed);
      assert.equal(d.recommended, 0);
      const first = d.realm === 1925;
      assert.deepEqual(d.reasons, [first ? "purchase_unresolved" : "equipped_unresolved"]);
      const expected = d.method === "production" ? (first && plan.input.spec === 72 ? 4 : 3) : 5;
      assert.equal(d.checked, expected + 1);
      assert.equal(d.alternatives, first ? expected : 0);
    }
  }
});
