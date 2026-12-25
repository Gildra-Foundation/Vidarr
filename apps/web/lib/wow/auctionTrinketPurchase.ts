import type { AuctionEnhancedRecommendation as Row } from "./auctionGearEnhancementStage";
import type { GearPlanSimulation } from "./auctionGearTypes";

const slots = ["TRINKET_1", "TRINKET_2"];

// Only a shopping decision. The two measured placements retain separate
// scores, and neither is a substitute for the other in the combat cache.
export function confirmedTrinketSwap(tied: Row[], measured: Row[], baseline: GearPlanSimulation) {
  if (tied.length !== 2 || baseline.iterations !== 2000 || baseline.simcModelWarningV1) return false;
  const [a, b] = tied;
  const others = measured.filter((row) => row !== a && row !== b);
  if (others.length !== measured.length - 2 || a.configuration.totalCopper !== b.configuration.totalCopper)
    return false;
  for (const row of tied) {
    const { configuration: c, simulation: s, purchases } = row;
    if (
      s.iterations !== 2000 ||
      s.engine !== baseline.engine ||
      s.simcModelWarningV1 ||
      !row.comparison.uncertainty.significant ||
      row.removedSlots?.length ||
      c.status !== "priced" ||
      c.ownedChanges?.length ||
      c.consumables.length ||
      c.slots.length !== 2 ||
      c.totalCopper !== c.itemsCopper ||
      purchases.length !== 2 ||
      purchases[0].auctionId === purchases[1].auctionId ||
      purchases[0].lotCostCopper + purchases[1].lotCostCopper !== c.totalCopper
    )
      return false;
    for (const slot of slots) {
      const item = purchases.find((p) => p.slotType === slot);
      const edit = c.slots.find((e) => e.slotType === slot);
      if (
        !item ||
        !edit ||
        item.variantKey !== edit.variantKey ||
        edit.enchantId ||
        edit.gemIds.some(Boolean) ||
        !Number.isSafeInteger(item.auctionId) ||
        item.auctionId <= 0 ||
        item.quantity !== 1
      )
        return false;
    }
    // Both placements must independently beat keeping the current loadout
    // and every other confirmed purchase at the same decision threshold.
    for (const control of [baseline, ...others.map((r) => r.simulation)]) {
      if (
        control.engine !== s.engine ||
        control.iterations !== s.iterations ||
        control.simcModelWarningV1 ||
        !(s.dps - control.dps > 3.6 * Math.hypot(s.dpsError, control.dpsError))
      )
        return false;
    }
  }
  return a.purchases.every((x) =>
    b.purchases.some(
      (y) =>
        x.slotType !== y.slotType &&
        x.auctionId === y.auctionId &&
        x.itemId === y.itemId &&
        x.variantKey === y.variantKey &&
        x.lotCostCopper === y.lotCostCopper,
    ),
  );
}
