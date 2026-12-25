import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
process.env.GILDRA_REGION_ARCHIVE = fileURLToPath(new URL("./fixtures/us-20261225-0018/", import.meta.url));
const { readMarket } = await import("../../../scripts/replay-auction-region.mjs");
const { coldModel, hybrid } = await import("../../../scripts/replay-auction-cold.mjs");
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
const native = { skip: !process.env.GILDRA_TEST_SOCKET_RESPONSE };
let screen;
function replay() {
  return (screen ??= hybrid(region, model, false, true));
}
test("an hourly refresh reuses only private scores identical to fresh SimC measurements", native, () => {
  const prior = fileURLToPath(new URL("./fixtures/us-20261225/", import.meta.url));
  const result = replayRefresh(prior, region, model, replay());
  assert.equal(result.elapsed, 3600000);
  assert.deepEqual(result.stages, [
    { before: 189, requested: 358, hits: 169 },
    { before: 29, requested: 71, hits: 26 },
    { before: 19, requested: 27, hits: 0 },
  ]);
});
const { budgetPlans, auditUpdate } = await import("../../../scripts/replay-auction-update.mjs");
let cachedPlans;
function fixedPlans() {
  return (cachedPlans ??= budgetPlans(region, model, replay().refined));
}
test("a cheap cap may require more verification than an unlimited search", native, () => {
  const plans = fixedPlans();
  assert.deepEqual(
    plans.map((p) => [p.gold, p.keys.length]),
    [
      [100, 19],
      [500, 68],
      [10000, 176],
      [null, 71],
    ],
  );
  assert.deepEqual(
    plans[0].scenarios.map((s) => s.costs.size),
    [12, 12, 0, 0, 4, 4, 1, 1, 0, 0],
  );
  for (const p of plans)
    for (const s of p.scenarios) {
      assert.equal(new Set(s.band).size, s.band.length);
      for (const id of s.band)
        assert.ok(s.costs.has(id) && (p.gold === null || s.costs.get(id) <= p.gold * 10000));
    }
});
test(
  "reuse the same short observations without exposing the full reference to recalibration",
  native,
  async () => {
    const { evaluateRefit } = await import("../../../scripts/replay-auction-refit.mjs");
    const { stage } = await import("../../../scripts/replay-auction-cold.mjs");
    const { scores } = stage(model, "oracle", model.keys, false);
    const result = evaluateRefit(region, model, replay(), scores);
    assert.deepEqual(
      [result.hosts, result.before.count, result.before.over, result.after.over],
      [83, 422, 68, 159],
    );
    assert.deepEqual([result.thresholds, result.plain, result.guarded], [1094, 1066, 1094]);
    assert.ok(result.after.max > result.before.max);
  },
);
test(
  "budget-specific shortlists and actual purchase decisions agree with the verified reference",
  native,
  async () => {
    const result = await auditUpdate(region, model, replay(), fixedPlans());
    const totals = (rows) => ["thresholds", "plain", "exact"].map((k) => rows.reduce((n, r) => n + r[k], 0));
    assert.deepEqual(totals(result.thresholds), [1094, 1070, 1094]);
    assert.deepEqual(totals(result.thresholds.filter((r) => [11, 3676].includes(r.realm))), [652, 633, 652]);
    assert.deepEqual([result.quality.all.over, result.quality.retained.over], [109, 68]);
    assert.deepEqual(
      result.budgets.map((b) => [b.eligible, b.hits, b.matches]),
      [
        [6, 6, 6],
        [9, 9, 9],
        [10, 10, 10],
        [10, 10, 10],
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
        assert.equal(d.purchase, scenario.expected.key);
        assert.ok(scenario.expected.copper > 0 && scenario.expected.copper <= d.budgetCopper);
      }
    }
  },
);
