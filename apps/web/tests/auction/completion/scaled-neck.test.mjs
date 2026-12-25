import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import vm from "node:vm";
import { strip, market, context } from "../reliability/market-harness.mjs";
import { archive, readMarket } from "../../../scripts/replay-auction-region.mjs";
import { catalogRestrictions } from "../../../scripts/replay-auction-necklaces.mjs";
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
const region = readMarket(),
  id = 271638,
  engine = "SimulationCraft 1210-01 · 18428cd";
const load = (name) => JSON.parse(readFileSync(join(archive, name + ".json")));
const ref = load("neck.references").find((r) => r.offer.itemId === id);
const control = load("neckrefs.scores").variants.find((v) => v.itemId === id);
const facts = new Map([...load("neck.scores").variants, control].map((v) => [v.key, v]));
const offers = [...region.realms.values()].flatMap((m) => m.offers.filter((o) => o.itemId === id));
const entity = { ...catalogRestrictions(region).get(id), inventoryType: 2, itemLevel: 219 };
test("both control budgets and every live instance must match independently", () => {
  assert.ok(!nativeMatchesItemReference(ref, control));
  assert.ok(scaledNeckControl(ref, control, engine));
  assert.ok(!scaledNeckControl(ref, control, "other"));
  const changed = structuredClone(ref);
  changed.stats[0].value++;
  assert.ok(!scaledNeckControl(changed, control, engine));
  assert.ok(!scaledNeckControl(ref, { ...control, itemLevel: 49 }, engine));
  assert.equal(offers.length, 21);
  for (const offer of offers) {
    const n = facts.get(auctionVariantKey(offer));
    assert.ok(scaledNeckVariant(offer, n));
    for (const key in n.stats)
      assert.ok(!scaledNeckVariant(offer, { ...n, stats: { ...n.stats, [key]: n.stats[key] + 1 } }));
    for (const patch of [
      { itemLevel: n.itemLevel + 1 },
      { nativeContentTuningV1: undefined },
      { nativeNoItemEffects: false },
      { key: control.key },
      { stats: { ...n.stats, strength: 1 } },
    ])
      assert.ok(!scaledNeckVariant(offer, { ...n, ...patch }));
    for (const patch of [
      { contextId: 0 },
      { bonusIds: [...offer.bonusIds, 777] },
      { modifiers: offer.modifiers.slice(1) },
    ]) {
      const changed = { ...offer, ...patch };
      assert.ok(!scaledNeckVariant(changed, { ...n, key: auctionVariantKey(changed) }));
    }
  }
});
const source = readFileSync(new URL("../../../lib/wow/auctionGearDiscovery.ts", import.meta.url), "utf8");
for (const fullMarket of [true, false])
  test("production discovery isolates a corrupt sibling, fullMarket=" + fullMarket, async () => {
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
      selectedSlots: ["NECK"],
      context: (slot) => ({ ...context(slot), characterLevel: 90 }),
      signal: new AbortController().signal,
      fullMarket,
    });
    assert.ok(!state.verifiedReferences.has(id));
    assert.ok(!state.rejectedReferences.has(id));
    assert.ok(state.rejectedVariants.has(bad));
    assert.equal(state.candidates.size, 2);
    assert.equal(d.auctionGearDiscoveryCoverage(state).dataComplete, false);
  });
