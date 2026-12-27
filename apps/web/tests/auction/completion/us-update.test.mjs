import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
process.env.GILDRA_REGION_ARCHIVE = fileURLToPath(new URL("./fixtures/us-20261225-0018/", import.meta.url));
const { readMarket } = await import("../../../scripts/replay-auction-region.mjs");
const { coldModel, stage } = await import("../../../scripts/replay-auction-cold.mjs");
const { counts } = await import("../../../scripts/replay-auction-necklaces.mjs");
const region = readMarket(),
  model = coldModel(region, true);
test("five US markets at one update bind the expanded admission rule to exact receipts", () => {
  assert.equal(region.manifest.region, "us");
  assert.ok(region.manifest.files.every((f) => f.sourceUpdatedAt === "2026-12-25T00:18:21.000Z"));
  assert.deepEqual(
    region.manifest.files.map((f) => [f.id, f.rows]),
    [
      [null, 166130],
      [127, 22894],
      [3693, 18971],
      [1151, 10258],
      [11, 41593],
      [3676, 57195],
    ],
  );
  assert.deepEqual(
    [model.itemIds.size, model.variants.size, model.candidates.size, model.keys.length],
    [236, 981, 390, 780],
  );
  assert.deepEqual(counts(model.lots), {
    admitted: 662,
    reference_mismatch: 484,
    effects_unverified: 172,
    limit_unverified: 38,
    reference_missing: 6,
    race_restricted: 2,
    class_restricted: 5,
  });
});
const { physicalKey, replayRefresh } = await import("../../../scripts/replay-auction-refresh.mjs");
test("a physical replay key separates actor, precision, gems and empty slots", () => {
  const key = physicalKey(model.input);
  const ids = model.keys.filter((k) => k.endsWith("/240983") && k.startsWith("auction:"));
  assert.equal(
    new Set(
      [...ids, "empty/0", "equipped/0", "equipped/240983", ids[0].replace("/240983", "/0")].flatMap((k) =>
        [100, 750, 2000].map((n) => key(k, n)),
      ),
    ).size,
    3 * (ids.length + 4),
  );
  const changed = physicalKey({ ...model.input, talents: model.input.talents + "A" });
  assert.notEqual(changed(ids[0], 100), key(ids[0], 100));
});
test("an hourly refresh reuses only private scores identical to fresh SimC measurements", () => {
  const prior = fileURLToPath(new URL("./fixtures/us-20261225/", import.meta.url));
  const result = replayRefresh(prior, region, model);
  assert.equal(result.elapsed, 3600000);
  assert.deepEqual([result.before, result.requested, result.hits], [335, 780, 322]);
});
const { budgetPlans, auditUpdate } = await import("../../../scripts/replay-auction-update.mjs");
const oracle = stage(model, "oracle", model.keys, false).scores;
const plans = budgetPlans(region, model, oracle);
test("each budget admits only affordable native gear and gem receipts", () => {
  assert.deepEqual(
    plans.map((p) => [p.gold, p.keys.length]),
    [
      [100, 19],
      [500, 144],
      [10000, 540],
      [null, 780],
    ],
  );
  assert.deepEqual(
    plans[0].scenarios.map((s) => s.costs.size),
    [12, 12, 0, 0, 4, 4, 1, 1, 0, 0],
  );
  for (const p of plans)
    for (const s of p.scenarios)
      for (const [id, cost] of s.costs)
        assert.ok(p.keys.includes(id) && (p.gold === null || cost <= p.gold * 10000));
});
test("budget-specific purchase decisions agree with native finalist confirmations", async () => {
  const result = await auditUpdate(region, model, oracle, plans);
  assert.equal(result.checked, 78);
  assert.deepEqual(
    result.budgets.map((b) => [b.eligible, b.confirm, b.kept]),
    [
      [6, 12, 4],
      [9, 23, 0],
      [10, 27, 0],
      [10, 27, 0],
    ],
  );
  assert.equal(result.decision.length, 35);
  assert.equal(result.decision.filter((d) => d.recommendations).length, 6);
  assert.equal(result.decision.filter((d) => d.reasons?.includes("purchase_unresolved")).length, 24);
  assert.equal(result.decision.filter((d) => d.reasons?.includes("equipped_unresolved")).length, 2);
  for (const d of result.decision) {
    const budget = result.budgets.find((b) => b.gold * 10000 === d.budgetCopper) ?? result.budgets.at(-1);
    const scenario = budget.comparisons.find((c) => c.realm === d.realm && c.mode === d.mode);
    assert.ok(scenario.eligible > 0);
    if (d.recommendations) {
      assert.equal(d.recommendations, 1);
      assert.equal(d.purchase, scenario.winner.key);
      assert.ok(scenario.winner.copper > 0 && scenario.winner.copper <= d.budgetCopper);
    }
  }
});
