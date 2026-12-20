import { gearNumbers, numericField } from "./auctionGearCore";
import { auctionPlanCost } from "./auctionGearPlanner";
import type { AuctionGearOption } from "./auctionGearTypes";

export type EnhancementRequest = { itemId: number; quantity: number; kind: "gem" | "enchant" };
export type ExactCommodityPrices = Record<string, { ladder: readonly (readonly [number, number])[] }>;
/** Exact unit-price ladders only. Display ladders with aggregated median tails are not quotes. */
export function exactCommodityCost(ladder: readonly (readonly [number, number])[], quantity: number): number | null {
  return exactCommodityQuote(ladder,quantity).totalCopper;
}
/** Existing installed enhancements stay with owned equipment; replacement consumables must be bought.
 * No ownership credit is inferred from equipped items. Compatibility is currently unavailable in
 * GearVariantMetadata, so requested improvements are NEVER budget-certified or sent to simulation. */
export function auctionGearCostBreakdown(options: AuctionGearOption[], requested: readonly EnhancementRequest[], prices: ExactCommodityPrices, budgetCopper: number) {
  if (!Number.isSafeInteger(budgetCopper) || budgetCopper < 0) throw new Error("invalid_budget");
  const itemsCopper = auctionPlanCost(options);
  const quantities = new Map<number, number>();
  for (const request of requested) {
    if (!Number.isSafeInteger(request.itemId) || request.itemId <= 0 || !Number.isSafeInteger(request.quantity) || request.quantity <= 0 || !["gem", "enchant"].includes(request.kind)) throw new Error("invalid_enhancement_request");
    const quantity = (quantities.get(request.itemId) ?? 0) + request.quantity;
    if (!Number.isSafeInteger(quantity)) throw new Error("invalid_commodity_quantity");
    quantities.set(request.itemId, quantity);
  }
  const enhancements = [...quantities].map(([itemId, quantity]) => ({ itemId, quantity,
    quotedCopper: prices[itemId] ? exactCommodityCost(prices[itemId].ladder, quantity) : null,
    compatibility: "unverified" as const }));
  return { itemsCopper, enhancements, totalCopper: requested.length ? null : itemsCopper,
    budgetCertified: !requested.length && itemsCopper <= budgetCopper,
    coverage: requested.length ? "enhancement_compatibility_unverified" as const : "items_only" as const,
    ownedImprovementPolicy: "preserve_installed_no_inventory_credit" as const };
}

/** A procurement quote consumes original price levels; no median aggregation or inventory credit. */
function priceRows(ladder: readonly (readonly [number, number])[]) {
  const input = new Float64Array(ladder.length*2);
  let i = 0;
  for (const [price,stock] of ladder) {
    input[i++] = numericField(price);
    input[i++] = numericField(stock);
  }
  return input;
}
export function exactCommodityQuote(ladder: readonly (readonly [number, number])[], quantity: number) {
  const input = priceRows(ladder);
  const result = gearNumbers(8,input,[numericField(quantity)],input.length + 2);
  const total = result[0];
  if (total < -1) throw new Error(["", "", "invalid_commodity_quantity", "invalid_commodity_ladder", "invalid_budget"][-total]);
  const levels: { unitCopper: number; quantity: number }[] = [];
  for (let j = 2; j < result.length; j += 2) levels.push({unitCopper: result[j], quantity: result[j+1]});
  return { totalCopper: total < 0 ? null : total, levels, missingQuantity: result[1] };
}

/** One evaluation owns one price snapshot. Capture each used ladder once; never
 * reuse a cache across a refreshed/mutated snapshot or expose its cached levels. */
export function createExactCommodityPriceCache(prices: ExactCommodityPrices) {
  type Quote = ReturnType<typeof exactCommodityQuote>;
  const items = new Map<number, { ladder: readonly (readonly [number, number])[] | undefined; quantities: Map<number, Quote> }>();
  const entry = (itemId: number, quantity: number) => {
    if (!Number.isSafeInteger(quantity) || quantity <= 0) throw new Error("invalid_commodity_quantity");
    let item = items.get(itemId);
    if (!item) {
      item = { ladder: prices[itemId]?.ladder.map(([price, available]) => [price, available] as const), quantities: new Map() };
      items.set(itemId, item);
    }
    let value = item.quantities.get(quantity);
    if (!value) {
      value = exactCommodityQuote(item.ladder ?? [],quantity);
      item.quantities.set(quantity, value);
    }
    return value;
  };
  return {
    tiers(itemId: number, count: number) {
      // Keep exactly the snapshot used to sort the axis. At most one purchase
      // per socket or enchant, even when the ladder contains millions of units.
      if (!Number.isInteger(count) || count < 1 || count > 180) throw new Error("invalid_commodity_quantity");
      const first = entry(itemId,1);
      if (count === 1) return Float64Array.of(first.totalCopper ?? -1);
      return gearNumbers(31,priceRows(items.get(itemId)!.ladder ?? []),[],count);
    },
    cost(itemId: number, quantity: number) { return entry(itemId, quantity).totalCopper; },
    quote(itemId: number, quantity: number): Quote {
      const value = entry(itemId, quantity);
      return { totalCopper: value.totalCopper, levels: value.levels.map(level => ({...level})),
        missingQuantity: value.missingQuantity };
    },
  };
}
