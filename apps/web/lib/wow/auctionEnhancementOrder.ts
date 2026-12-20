import { gearNumbers } from "./auctionGearCore";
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
    const rows: number[] = [];
    axis.forEach(({enhancement:e,retained},index)=>{
      if (!e || retained) return;
      const delta = ratings(e,host.slotType);
      if (!delta) return;
      const id=e.consumableItemId, count=demand.get(id) ?? 0;
      const total=cost(id,count+1);
      if (total!==null) rows.push(index,total,count ? cost(id,count)! : 0,...delta);
    });
    const deltas = gearNumbers(40,new Float64Array(rows),[available,...net,...before],rows.length);
    if (!deltas.length) return indices;
    const predictions = [base,Number(value),axis.length];
    for(let i=0;i<deltas.length;i+=7)
      predictions.push(estimate(Array.from(deltas.subarray(i+3,i+7))) ?? NaN);
    const ranked = gearNumbers(41,deltas,predictions,5+axis.length);
    if (!ranked.length) return indices;
    available=ranked[0];
    net=Array.from(ranked.subarray(1,5));
    const result=Array.from(ranked.subarray(5));
    const item=axis[result[0]].enhancement!.consumableItemId;
    demand.set(item,(demand.get(item) ?? 0)+1);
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
    const kinds=Float64Array.from(axis,c=>!c.enhancement || c.retained ? 0 :
      ratings(c.enhancement,slots[c.slot].slotType) ? 1 : 2);
    const candidates=[...(peak?.[digit] ?? [0,1,2]).slice(0,3),...(value?.[digit] ?? [0,1,2]).slice(0,3)];
    return Array.from(gearNumbers(42,kinds,candidates,axis.length),index=>axis[index]);
  });
}
