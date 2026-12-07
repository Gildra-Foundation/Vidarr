import type { Enhancement, EnhancementSlot } from "./auctionGearEnhancementOptimizer";
import { directRatingHint } from "./auctionEnhancementCatalog";
import { midnightGemRating90 } from "./auctionMidnightGemRatings";
import { combinedRingRatings90, ringScrollRating90 } from "./auctionRingRatings";

type Choice = { slot: number; socket: number | null; enhancement: Enhancement | null; retained: boolean };
const zero = [0, 0, 0, 0];

function ratings(effect: Enhancement | null | undefined, slot: string) {
  if (!effect) return zero;
  if (effect.kind === "gem") {
    return midnightGemRating90(effect.simulationId)?.ratings ?? combinedRingRatings90(0, effect.simulationId) ?? directRatingHint("gem", effect.simulationId);
  }
  const packed = slot === "FINGER_1" || slot === "FINGER_2" ? ringScrollRating90(effect.simulationId) : undefined;
  return packed === undefined ? directRatingHint("enchant", effect.simulationId) : zero.map((_, i) => Math.floor(packed / 128 ** i) % 128);
}

/** Permute digits only. Original choice indices, price witnesses and
 * eligibility checks still describe the same Cartesian product. */
export function enhancementOrder(axes: readonly Choice[][], slots: readonly EnhancementSlot[],
  estimate: (net: number[]) => number | undefined, cost: (id: number, count: number) => number | null,
  remaining: number, value: boolean) {
  let net = zero, available = remaining, changed = false;
  const demand = new Map<number, number>();
  // Highest radix digits change least often. Pick their promising gem first,
  // then rank faster digits (including the enchant) against that net change.
  const order = axes.slice().reverse().map(axis => {
    const indices = axis.map((_, i) => i);
    if (axis.length < 2) return indices;
    const { slot, socket } = axis[0], host = slots[slot];
    const before = ratings(socket === null ? host.installed?.enchant : host.installed?.gems[socket], host.slotType);
    const base = estimate(net);
    if (!before || base === undefined) return indices;
    const ranked = axis.flatMap(({ enhancement: e, retained }, index) => {
      if (!e || retained) return [];
      const delta = ratings(e, host.slotType);
      if (!delta) return [];
      const id = e.consumableItemId, count = demand.get(id) ?? 0;
      const total = cost(id, count + 1);
      if (total === null) return [];
      const price = total - (count ? cost(id, count)! : 0);
      if (price <= 0 || price > available) return [];
      const next = net.map((n, i) => n + delta[i] - before[i]);
      const prediction = estimate(next);
      if (prediction === undefined || prediction <= base) return [];
      const score = (prediction - base) / (value ? price : 1);
      return [{ index, id, next, price, score }];
    });
    if (!ranked.length) return indices;
    ranked.sort((a, b) => b.score - a.score || a.price - b.price || a.index - b.index);
    const best = ranked[0];
    net = best.next;
    available -= best.price;
    demand.set(best.id, (demand.get(best.id) ?? 0) + 1);
    // Leave unmodelled effects in the exploration pool, including procs.
    const selected = new Set(ranked.map(r => r.index));
    const result = [...selected, ...indices.filter(i => !selected.has(i))];
    if (result.some((v, i) => v !== i)) changed = true;
    return result;
  });
  return changed ? order.reverse() : undefined;
}

// Only the bounded preview uses this subset. The complete pass always
// starts from the original catalog, including every proc and price ladder.
export function enhancementShortlist<T extends Choice>(axes: T[][], slots: readonly EnhancementSlot[],
  estimate: ((net: number[]) => number | undefined) | undefined,
  cost: (id: number, count: number) => number | null, remaining: number) {
  const peak = estimate && enhancementOrder(axes, slots, estimate, cost, remaining, false);
  const value = estimate && enhancementOrder(axes, slots, estimate, cost, remaining, true);
  return axes.map((axis, digit) => {
    // Axes already contain affordable purchases in ascending price order.
    const keep = new Set([0, 1, ...(peak?.[digit] ?? [0, 1, 2]).slice(0, 3),
      ...(value?.[digit] ?? [0, 1, 2]).slice(0, 3)]);
    const special = axis.findIndex(c => c.enhancement && !c.retained &&
      !ratings(c.enhancement, slots[c.slot].slotType));
    return axis.filter((c, i) => !c.enhancement || c.retained || i === special || keep.has(i));
  });
}
