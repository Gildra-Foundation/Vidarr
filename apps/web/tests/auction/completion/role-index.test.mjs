import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { readMarket } from "../../../scripts/replay-auction-region.mjs";
import {
  auctionGearDiscoveryCoverage,
  createAuctionGearDiscovery,
  refreshAuctionGearDiscovery,
} from "../../../lib/wow/auctionGearDiscovery.ts";
import { prepareGearMarket } from "../../../lib/wow/auctionGearCore.ts";
import { auctionVariantKey, supportedAuctionModifiers } from "../../../lib/wow/auctionItemVariant.ts";

function verify(state, market, budget) {
  const expected = new Map(),
    unsupported = new Map();
  let affordable = 0;
  for (const lot of market.offers) {
    if (lot.buyoutCopper > budget) continue;
    affordable++;
    if (!supportedAuctionModifiers(lot.modifiers)) {
      unsupported.set(lot.itemId, (unsupported.get(lot.itemId) ?? 0) + 1);
      continue;
    }
    assert.ok(!expected.has(lot.auctionId));
    expected.set(lot.auctionId, lot);
  }
  const coverage = auctionGearDiscoveryCoverage(state);
  assert.ok(coverage.balanced && coverage.sourceBalanced);
  assert.equal(coverage.affordableLots, affordable);
  assert.deepEqual(state.unsupportedLotsByItem, unsupported);
  for (const [key, lots] of state.offers) {
    assert.ok(lots.length);
    for (const lot of lots) {
      // An equal lot count can hide an omitted auction and a duplicated one.
      assert.equal(lot, expected.get(lot.auctionId));
      assert.equal(auctionVariantKey(lot), key);
      expected.delete(lot.auctionId);
    }
  }
  assert.equal(expected.size, 0);
}

for (const snapshot of ["eu-20261225-0622", "us-20261225-0018"]) {
  test(snapshot + " retains each physical lot and its tuple through budget changes", () => {
    const region = readMarket(fileURLToPath(new URL("./fixtures/" + snapshot, import.meta.url)));
    for (const market of region.realms.values()) {
      const initial = 12500000;
      const state = createAuctionGearDiscovery(market, initial);
      verify(state, market, initial);
      prepareGearMarket(market.offers);
      for (const budget of [0, Number.MAX_SAFE_INTEGER, initial]) {
        state.budgetCopper = budget;
        refreshAuctionGearDiscovery(state, market);
        verify(state, market, budget);
      }
    }
  });
}
