import type { AuctionShoppingRow, CheckedShoppingRow } from "./auctionShoppingList";
import { auctionPlanCost } from "./auctionGearPlanner";
import type { AuctionGearResult } from "./auctionGearResult";
import type { AuctionOffer } from "./auctionMarket";
import { exactCommodityQuote } from "./auctionGearCost";

/** Only server-owned result rows reach this function. Client checkmarks are notes,
 * never proof of in-game ownership and never inputs to gear simulations. */
export function checkAuctionShoppingRows(rows: AuctionShoppingRow[], purchasedKeys: readonly string[],
  offers: Array<AuctionOffer & { variantKey: string }>, prices: Record<string, { ladder: [number, number][] }>): CheckedShoppingRow[] {
  const purchased = new Set(purchasedKeys), byId = new Map(offers.map(offer => [offer.auctionId, offer]));
  return rows.map(row => {
    if (purchased.has(row.key)) return { ...row, status: "purchased", currentCopper: 0 };
    let currentCopper: number | null;
    if (row.kind === "item") {
      const offer = byId.get(row.auctionId!);
      if (!offer) return { ...row, status: "missing", currentCopper: null };
      if (offer.itemId !== row.itemId || offer.variantKey !== row.variantKey || offer.quantity !== row.quantity)
        return { ...row, status: "changed", currentCopper: null };
      currentCopper = offer.buyoutCopper;
    } else {
      const price = prices[row.itemId];
      currentCopper = price ? exactCommodityQuote(price.ladder, row.quantity).totalCopper : null;
      if (currentCopper === null) return { ...row, status: "missing", currentCopper: null };
    }
    return { ...row, currentCopper, status: currentCopper === row.quotedCopper ? "available" : "repriced" };
  });
}

export function remainingShoppingCost(rows: Array<{ currentCopper: number | null }>): number | null {
  if (rows.some(row => row.currentCopper === null)) return null;
  const total = rows.reduce((sum, row) => sum + row.currentCopper!, 0);
  return Number.isSafeInteger(total) ? total : null;
}

// Validate the original physical copies before buildAuctionShoppingRows
// collapses a multi-slot stack into one whole-lot payment.
export function validShoppingReceipt(result: AuctionGearResult, budget: number): boolean {
  if (!Number.isSafeInteger(budget) || budget < 0 || !Array.isArray(result.purchases)) return false;
  const options = result.purchases.map(p => ({
    auctionId: p.auctionId, costCopper: p.lotCostCopper, quantity: p.quantity,
    variantKey: p.variantKey, candidate: { itemId: p.itemId, slotType: p.slotType },
  }));
  if (options.some(o => !Number.isSafeInteger(o.candidate.itemId) || o.candidate.itemId <= 0 ||
    !o.variantKey || !o.candidate.slotType)) return false;
  try {
    if (auctionPlanCost(options) !== result.itemsCopper || result.itemsCopper > budget) return false;
  } catch (error) {
    if (error instanceof Error && ["invalid_auction_selection", "auction_quantity_exceeded", "invalid_budget"].includes(error.message)) return false;
    throw error;
  }
  // Optimizer quotes are aggregated per commodity. Repeated rows could
  // otherwise spend the same cheapest tier of the price ladder twice.
  const seen = new Set<number>();
  let total = result.itemsCopper;
  for (const row of result.enhancement?.configuration.consumables ?? []) {
    if (seen.has(row.itemId) || !Number.isSafeInteger(row.itemId) || row.itemId <= 0 ||
        !Number.isSafeInteger(row.quantity) || row.quantity <= 0 || !["gem","enchant"].includes(row.kind)) return false;
    seen.add(row.itemId);
    if (row.quotedCopper === null) {
      if (result.totalCopper !== null) return false;
    } else {
      if (!Number.isSafeInteger(row.quotedCopper) || row.quotedCopper <= 0) return false;
      total += row.quotedCopper;
    }
  }
  return Number.isSafeInteger(total) && total <= budget && (result.totalCopper === null || result.totalCopper === total);
}

/** A checkmark contains no evidence of what was actually paid. */
export function shoppingBudget(rows: CheckedShoppingRow[], budgetCopper: number, completeQuote: boolean) {
  const remainingCopper = remainingShoppingCost(rows);
  const budgetStatus = remainingCopper === null ? "unknown"
    : remainingCopper > budgetCopper ? "over"
    : !completeQuote || rows.some(row => row.status === "purchased") ? "unknown" : "within";
  return { remainingCopper, budgetCopper, budgetStatus };
}
