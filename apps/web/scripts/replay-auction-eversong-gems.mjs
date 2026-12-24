import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { isDeepStrictEqual } from "node:util";
import { prepareEversong } from "./replay-auction-eversong.mjs";
import { exactCommodityQuote } from "../lib/wow/auctionGearCost.ts";
import { evaluateAuctionEnhancementStage } from "../lib/wow/auctionGearEnhancementStage.ts";
import { customizedAuctionGearOptions } from "../lib/wow/auctionGearEnhancedConfiguration.ts";
import { nativeGearSimulationMeasurement, prepareGearChange } from "../lib/wow/gearSimulation.ts";
import { validatedAuctionEnhancementMetadata } from "../lib/wow/auctionItemVariant.ts";

const archive = new URL("../../../reports/2026-11-16/auction-live-enhanced-performance/", import.meta.url);
const read = (name) => JSON.parse(readFileSync(new URL("neck100-v3-" + name + ".json", archive)));
export function gemEvidence() {
  return { costs: read("gem-costs"), quotes: read("serial-checkpoint").stage.quotes, trace: read("serial").trace };
}

export async function replayGems(full, gems, { costs, quotes, trace } = gemEvidence()) {
  const { input, snapshot } = prepareEversong("neck100-v3");
  const { equipment, loadout, budgetCopper, specId, encounter, market } = snapshot;
  assert.equal(input.sha256, full.sha256);
  assert.equal(input.sha256, gems.sha256);
  assert.equal(costs.budgetCopper, budgetCopper);
  for (const source of [quotes, costs]) assert.equal(source.sourceUpdatedAt, market.sourceUpdatedAt);
  const baseline = nativeGearSimulationMeasurement(full.baseline["auction-finalist"]);
  const options = snapshot.options.filter(
    (o) => validatedAuctionEnhancementMetadata(full.scores[o.variantKey].native)?.socketCount,
  );
  assert.equal(options.length, 4);
  for (const o of options) {
    const native = full.scores[o.variantKey].native;
    assert.equal(native.metadataVersion, 3);
    assert.deepEqual(native.enhancements.socketColors, [14, 0, 0]);
    assert.deepEqual(native.enhancements, o.candidate.variants[0].resolution.enhancements);
  }
  const expected = new Map();
  for (const row of costs.rows) {
    const { mechanicalKey: key, gearChanges, gemPrices, affordablePhysicalOptions } = row;
    const archived = trace.find((t) => t.key === key);
    assert.deepEqual(archived.changes, gearChanges);
    assert.deepEqual(archived.simulation, row.simulation);
    assert.equal(gearChanges.length, 1);
    const [change] = gearChanges;
    assert.equal(change.gemIds.length, 1);
    const [itemId] = change.gemIds;
    const quote = exactCommodityQuote(quotes.prices[itemId].ladder, 1);
    assert.deepEqual(
      gemPrices,
      quote.levels.map((level) => ({ itemId, ...level })),
    );
    assert.equal(quote.missingQuantity, 0);
    const score = nativeGearSimulationMeasurement(gems.scores[key]);
    assert.equal(score.engine, baseline.engine);
    assert.equal(score.iterations, 750);
    const matches = [];
    for (const option of options) {
      const variant = input.variants.find((v) => v.key === option.variantKey);
      if (!isDeepStrictEqual({ ...variant.change, gemIds: [itemId] }, change)) continue;
      const totalCopper = option.costCopper + quote.totalCopper;
      if (totalCopper > budgetCopper) continue;
      matches.push({
        optionId: option.id,
        auctionId: option.auctionId,
        itemCopper: option.costCopper,
        consumablesCopper: quote.totalCopper,
        totalCopper,
      });
      const id = option.id + "/" + itemId;
      assert.ok(!expected.has(id));
      expected.set(id, { score, totalCopper, change });
    }
    assert.ok(matches.length);
    assert.deepEqual(matches, affordablePhysicalOptions);
  }
  assert.equal(Object.keys(gems.scores).length, costs.rows.length);
  // Independently enumerate the original single-unit market, including
  // offers absent from the archived trace and the current optimizer.
  const affordable = new Set();
  assert.equal(Object.keys(quotes.prices).length, 75);
  for (const [gem, { ladder }] of Object.entries(quotes.prices)) {
    const cheapest = Math.min(...ladder.filter(([, count]) => count > 0).map(([price]) => price));
    for (const option of options) {
      if (option.costCopper + cheapest <= budgetCopper) affordable.add(option.id + "/" + gem);
    }
  }
  assert.deepEqual(new Set(expected.keys()), affordable);
  const seen = new Set(),
    results = [],
    missingPrices = new Set();
  const now = Date.now;
  try {
    Date.now = () => Date.parse(quotes.fetchedAt);
    for (const option of options) {
      const state = { checkpoints: {} };
      const bare = nativeGearSimulationMeasurement(full.scores[option.variantKey].finalist);
      let result;
      for (let turn = 0; turn < 100; turn++) {
        result = await evaluateAuctionEnhancementStage({
          finalists: [{ label: "exhaustive", options: [option] }],
          equipment,
          loadout,
          specId,
          level: 90,
          region: market.region,
          engine: baseline.engine,
          profileFingerprint: input.sha256,
          encounter,
          budgetCopper,
          objective: "dps",
          baseline,
          selectedSlots: snapshot.selectedSlots,
          exhaustive: true,
          signal: new AbortController().signal,
          shouldYield: () => false,
          state,
          quote: async (_, ids) => {
            for (const id of ids) if (!quotes.prices[id]) missingPrices.add(id);
            return quotes;
          },
          simulate: async () => assert.fail("expected priced configuration"),
          simulateConfiguration: async (items, config) => {
            const [selected] = customizedAuctionGearOptions(items, config);
            const change = prepareGearChange({ ...selected, slotType: "NECK", equipment, loadout });
            change.modifiers?.sort((a, b) => a.type - b.type);
            const gem = change.gemIds?.[0] ?? 0;
            const id = option.id + "/" + gem;
            const measurement = gem
              ? expected.get(id)
              : {
                  score: bare,
                  totalCopper: option.costCopper,
                  change: input.variants.find((v) => v.key === option.variantKey).change,
                };
            assert.ok(measurement, id);
            assert.deepEqual(change, measurement.change);
            assert.equal(config.totalCopper, measurement.totalCopper);
            seen.add(id);
            results.push({ lot: option.auctionId, gem, copper: config.totalCopper, dps: measurement.score.dps });
            return measurement.score;
          },
        });
        if (result.complete) break;
      }
      assert.equal(result.status, "ready", JSON.stringify(result.reasons));
      const best = Math.max(...results.filter((r) => r.lot === option.auctionId).map((r) => r.dps));
      assert.equal(result.recommendations[0].simulation.dps, best);
    }
  } finally {
    Date.now = now;
  }
  assert.deepEqual(seen, new Set([...expected.keys(), ...options.map((o) => o.id + "/0")]));
  results.sort((a, b) => b.dps - a.dps || a.copper - b.copper);
  return {
    count: seen.size,
    missingPrices: missingPrices.size,
    baseline: baseline.dps,
    best: results[0],
    bare: results.find((r) => !r.gem),
  };
}
