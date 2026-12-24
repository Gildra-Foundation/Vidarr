// Feed every affordable upgrade of a purchased ring back to the same SimC
// worker. The equipment planner still receives the bare measurement.
import { parseAuctionListings } from "../lib/wow/auctionBrowser.ts";
import { summarizeAuctions } from "../lib/wow/auctionMarketSummary.ts";
import { auctionEnhancementCatalogInfo as catalog, resolveExactEnhancements, normalizedEnhancement } from "../lib/wow/auctionEnhancementCatalog.ts";
import { optimizeAuctionGearEnhancements } from "../lib/wow/auctionGearEnhancementOptimizer.ts";
import { receiptChecker } from "./replay-auction-receipt.mjs";

export function ringUpgrades(offers, regional, metadata, engine) {
  if (engine.build !== catalog.build || !catalog.simcRevision.startsWith(engine.revision) ||
      engine.revision.length < 7) throw new Error("Unmatched enhancement data");
  const prices = Object.fromEntries(summarizeAuctions(parseAuctionListings(regional, "commodities")));
  const check = receiptChecker(offers, prices);
  const available = rows => rows.filter(r => prices[r.consumableItemId]).map(normalizedEnhancement);
  function resolve(slot) {
    const item = metadata[slot.variantKey];
    // Match nativeSocketGemMask in backend/internal/rotationlab/gear_variants.go.
    // The SimC JSON contains socket indices. Index 14 is not prismatic.
    const socketColors = item.socket_colors.map(index => {
      if (index === 0 || index === 7) return index === 7 ? 14 : 0;
      throw new Error("Unsupported native socket");
    });
    const data = resolveExactEnhancements({ itemId: item.id, inventoryType: item.inventory_type,
      itemClassId: item.item_class, itemSubclassId: item.item_subclass, itemLevel: item.ilevel,
      socketColors, build: catalog.build, revision: catalog.simcRevision, engine: "SimulationCraft" }, { level: 90 });
    if (!data.verified || data.coverageGaps?.length) throw new Error("Incomplete ring catalog");
    return { verified: true, enchantApplicable: data.enchantApplicable,
      enchantChoices: available(data.enchantChoices),
      gemChoices: Object.fromEntries(Object.entries(data.gemChoices).map(([k, v]) => [k, available(v)])) };
  }
  return async (receipt, bare, measure) => {
    const { itemsCopper, purchases } = receipt.result;
    if (!purchases.length) return;
    const slots = purchases.map(({ slotType, variantKey }) => ({
      slotType, variantKey, metadataKey: variantKey, owned: false,
      sockets: metadata[variantKey].socket_colors.flatMap((index, i) => index ? [{ key: String(i), type: "prismatic" }] : []),
    }));
    const input = {
      slots, itemsCopper, budgetCopper: receipt.budgetCopper, character: {}, exhaustive: true,
      catalog: { version: catalog.simcRevision, complete: true, resolve },
      prices: { sourceUpdatedAt: new Date().toISOString(), prices },
      simulationIdentity: JSON.stringify(slots), signal: new AbortController().signal,
      limits: { configurations: 128, simulations: 12, finalists: 3 },
      simulate: async configuration => {
        if (!configuration.consumables.length) return bare;
        const result = { ...receipt.result, totalCopper: configuration.totalCopper, enhancement: { configuration } };
        const proposal = { result, budgetCopper: receipt.budgetCopper };
        if (!check(proposal).exact) throw new Error("Invalid combined receipt");
        return measure(proposal);
      },
    };
    for (;;) {
      const result = await optimizeAuctionGearEnhancements(input);
      if (result.complete) {
        if (result.searchLimited && result.reasons.some(r => !["over_budget","price_unknown_or_insufficient_quantity"].includes(r)))
          throw new Error("Incomplete enhancement search " + result.reasons.join(","));
        return;
      }
      if (!result.visited && !result.simulations) throw new Error("Stalled enhancement search");
      input.checkpoint = result.checkpoint;
    }
  };
}
