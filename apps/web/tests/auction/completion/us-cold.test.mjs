import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { auctionVariantKey } from "../../../lib/wow/auctionItemVariant.ts";
import { scaledNeckVariant } from "../../../lib/wow/auctionNeckBudget.ts";

process.env.GILDRA_REGION_ARCHIVE = fileURLToPath(new URL("./fixtures/us-20261225/", import.meta.url));
const { readMarket } = await import("../../../scripts/replay-auction-region.mjs");
const { coldModel, auditCold, expandedCoverage, compareGuard } = await import(
  "../../../scripts/replay-auction-cold.mjs"
);
const region = readMarket();
const model = coldModel(region);
test("three US realms share an update and the held-out model has no EU scores", () => {
  assert.equal(region.manifest.region, "us");
  assert.deepEqual(
    region.manifest.files.map((f) => [f.id, f.rows]),
    [
      [null, 166192],
      [127, 24215],
      [3693, 19309],
      [1151, 10265],
    ],
  );
  assert.equal(model.lots.length, 499);
  assert.equal(model.variants.size, 412);
  assert.equal(model.candidates.size, 187);
  assert.equal(model.keys.length, 335);
  const oldScale = model.lots.filter((l) => l.item === 224594);
  assert.equal(oldScale.length, 6);
  assert.ok(oldScale.every((l) => l.reason === "reference_mismatch" && !model.candidates.has(l.key)));
  assert.ok(!model.scores);
  assert.equal(model.input.equipment.equipped_items.find((x) => x.slot.type === "HEAD").item.id, 249952);
  assert.equal(
    model.input.equipment.equipped_items.find((x) => x.slot.type === "HEAD").sockets[0].item.id,
    240900,
  );
});
test("client level 305 and the speed bonus are admitted only with exact stats", () => {
  const extended = coldModel(region, true);
  const extra = [...region.realms.values()].flatMap((r) =>
    r.offers.filter((o) => o.itemId === 271638 && o.bonusIds.includes(12841)),
  );
  assert.equal(extra.length, 4);
  assert.equal(extended.keys.length, 347);
  assert.equal(extra.filter((o) => o.bonusIds.includes(42)).length, 1);
  for (const offer of extra) {
    const key = auctionVariantKey(offer),
      n = model.variants.get(key);
    assert.equal(n.itemLevel, 305);
    assert.ok(!model.candidates.has(key) && extended.candidates.has(key));
    assert.ok(scaledNeckVariant(offer, n));
    assert.ok(!scaledNeckVariant(offer, { ...n, stats: { ...n.stats, speed_rating: 59 } }));
    assert.ok(!scaledNeckVariant(offer, { ...n, itemLevel: 308 }));
  }
});
test(
  "fixed M28 threshold on unseen US auctions reports misses and rejects uncertain upgrades",
  { skip: !process.env.GILDRA_TEST_SOCKET_RESPONSE },
  async () => {
    const result = await auditCold(region, model);
    assert.deepEqual(result.receipts, [227, 134, 78]);
    assert.deepEqual(
      [result.total, result.probes, result.estimated, result.retry, result.retained],
      [335, 106, 229, 83, 146],
    );
    const total = (k) => result.ranks.reduce((s, r) => s + r[k], 0);
    assert.deepEqual(
      result.band.results.map((r) => r.hits),
      [102, 104, 72, 74, 36, 38],
    );
    assert.deepEqual(["thresholds", "native", "before", "hits", "promoted"].map(total), [428, 418, 415, 413, 416]);
    assert.deepEqual(result.match, [true, false, true, true, true, true]);
    assert.equal(result.over, 37);
    assert.equal(result.directOver, 179);
    assert.equal(Math.round(result.max * 1000), 1371);
    assert.ok(result.decision.every((d) => !d.recommendations && d.reasons.includes("purchase_unresolved")));
    const expanded = expandedCoverage(region, model);
    assert.equal(expanded.extra, 12);
    assert.equal(expanded.lots.admitted, 253);
    assert.deepEqual(expanded.winners, result.oracleWinners);
  },
);
test(
  "an expanded native check recovers the missed leader while preserving uncertain purchase status",
  { skip: !process.env.GILDRA_TEST_SOCKET_RESPONSE },
  async () => {
    const result = await compareGuard(region, model);
    assert.deepEqual(result.candidateCounts, [7, 9, 13, 14, 5, 5]);
    assert.equal(result.checked, 29);
    assert.equal(result.confirmed, 19);
    assert.ok(result.matches.every(Boolean));
    assert.ok(result.decision.every((d) => !d.recommendations && d.reasons.includes("purchase_unresolved")));
  },
);
test(
  "reuse short checks for a second fit and track the increase in threshold violations",
  { skip: !process.env.GILDRA_TEST_SOCKET_RESPONSE },
  async () => {
    const { evaluateRefit } = await import("../../../scripts/replay-auction-refit.mjs");
    const { hybrid, stage } = await import("../../../scripts/replay-auction-cold.mjs");
    const h = hybrid(region, model, false, true);
    const { scores } = stage(model, "oracle", model.keys, false);
    const result = evaluateRefit(region, model, h, scores);
    assert.deepEqual([result.hosts, result.before.over, result.after.over], [39, 14, 54]);
    assert.deepEqual([result.thresholds, result.plain, result.guarded], [428, 418, 428]);
    assert.ok(result.after.max < result.before.max && result.after.max > 0.5);
  },
);
