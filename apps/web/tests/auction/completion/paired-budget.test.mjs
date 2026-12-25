import test from "node:test";
import assert from "node:assert/strict";
import { rankRings, screenPurchases } from "../../../scripts/replay-auction-ring-combat.mjs";

test("the single-budget frontier matches the final price prefix without storing earlier bands", () => {
  const purchases = Array.from({ length: 500 }, (_, i) => ({ key: String(i), cost: Math.floor(i / 2) + 1 }));
  const scores = new Map(
    purchases.map(({ key }, i) => [key, { dps: 1000 + Math.sin(i) * 100, dpsError: i % 11 }]),
  );
  scores.set("+", { dps: 1010, dpsError: 5 });
  const market = { realm: 1, gold: 1 };
  const audit = screenPurchases(market, "+", purchases, scores);
  const single = screenPurchases(market, "+", purchases, scores, false);
  assert.equal(audit.prefixes.length, 250);
  assert.deepEqual(single.prefixes, [{ band: audit.prefixes.at(-1).band }]);
});
test("a budget below every offer keeps the equipped control and has no price thresholds", () => {
  const scores = new Map([["+", { dps: 1000, dpsError: 10 }]]);
  const empty = screenPurchases({ realm: 1, gold: 0 }, "+", [], scores);
  const ranking = rankRings([empty], scores);
  assert.deepEqual(ranking.keys, ["+"]);
  assert.equal(ranking.checked, 1);
  assert.equal(ranking.results[0].thresholds, 0);
  assert.deepEqual(ranking.results[0].all, []);
});
