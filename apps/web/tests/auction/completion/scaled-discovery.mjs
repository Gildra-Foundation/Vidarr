import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import vm from "node:vm";
import { strip, market, context } from "../reliability/market-harness.mjs";

import { scaledNeckControl, scaledNeckVariant } from "../../../lib/wow/auctionNeckBudget.ts";
import { auctionSummarySlotMatch } from "../../../lib/wow/gearCompatibility.ts";
import { normalizeGearCandidate } from "../../../lib/wow/gearCandidates.ts";
import { auctionVariantKey, resolvedAuctionVariant } from "../../../lib/wow/auctionItemVariant.ts";
import { supportedAuctionModifiers } from "../../../lib/wow/gearItemModifiers.ts";
import { gearMarketIndex, gearNumbers } from "../../../lib/wow/auctionGearCore.ts";
import {
  AUCTION_ITEM_REFERENCE_TTL_MS,
  equippedAuctionReferences,
  nativeMatchesItemReference,
} from "../../../lib/wow/auctionItemReference.ts";
import { scaledTrinketControl, scaledTrinketVariant } from "../../../lib/wow/auctionTrinketBudget.ts";
const source = readFileSync(new URL("../../../lib/wow/auctionGearDiscovery.ts", import.meta.url), "utf8");
export async function assertScaledDiscovery({ offers, id, entity, ref, facts, engine, slot, fullMarket }) {
  const rows = offers.slice(0, 3);
  const bad = auctionVariantKey(rows[0]);
  const d = new vm.Script(
    strip(source) + "\n;({createAuctionGearDiscovery,advanceAuctionGearDiscovery,auctionGearDiscoveryCoverage})",
  ).runInNewContext({
    Map,
    Set,
    Date,
    Object,
    Number,
    JSON,
    scaledTrinketControl,
    scaledTrinketVariant,
    scaledNeckControl,
    scaledNeckVariant,
    auctionSummarySlotMatch,
    normalizeGearCandidate,
    auctionVariantKey,
    resolvedAuctionVariant,
    supportedAuctionModifiers,
    gearMarketIndex,
    gearNumbers,
    AUCTION_ITEM_REFERENCE_TTL_MS,
    equippedAuctionReferences,
    nativeMatchesItemReference,
    lookupGearRecords: async () => [entity],
    gearEntityDetails: async () => [entity],
    getAuctionItemReferences: async () => new Map([[id, ref]]),
    resolveAuctionVariants: async ({ offers }) => ({
      engine,
      batchLimit: 64,
      variants: new Map(
        offers.map(({ offer }) => {
          const k = auctionVariantKey(offer),
            v = facts.get(k);
          return [k, k === bad ? { ...v, stats: {} } : v];
        }),
      ),
    }),
  });
  const state = d.createAuctionGearDiscovery(market(rows), Math.max(...rows.map((o) => o.buyoutCopper)));
  state.variantBatchLimit = 64;
  await d.advanceAuctionGearDiscovery(state, {
    locale: "en_US",
    region: "eu",
    token: "offline",
    spec: "fury-warrior",
    characterLevel: 90,
    selectedSlots: [slot],
    context: (slot) => ({ ...context(slot), characterLevel: 90 }),
    signal: new AbortController().signal,
    fullMarket,
  });
  assert.ok(!state.verifiedReferences.has(id));
  assert.ok(!state.rejectedReferences.has(id));
  assert.ok(state.rejectedVariants.has(bad));
  assert.equal(state.candidates.size, 2);
  assert.equal(d.auctionGearDiscoveryCoverage(state).dataComplete, false);
}
