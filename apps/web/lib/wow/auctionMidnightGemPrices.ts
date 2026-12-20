import { enchantPairTable, gearNumbers } from "./auctionGearCore";
import { weaponScrollPower90 } from "./auctionGearMechanicalCache";
import type { Enhancement, EnhancementSlot } from "./auctionGearEnhancementOptimizer";
import { midnightGemRating90 } from "./auctionMidnightGemRatings";
import { combinedRingRatings90, isDirectRingEnchant } from "./auctionRingRatings";

type Choice = { slot: number; socket: number | null; enhancement: Enhancement | null; retained: boolean };

// Holding the two purchased weapons fixed, find the cheapest reachable pair of
// scrolls for each integer spell-power total. Exclude commodities that other
// axes can consume, and global enchant restrictions on any applicable host.
function cheaperWeaponScrolls(axes: Choice[][], slots: readonly EnhancementSlot[], cost: (id: number, n: number) => number) {
  const hands = ["MAIN_HAND", "OFF_HAND"].map(slot => axes.findIndex(choices => {
    const first = choices[0], host = slots[first.slot];
    return first.socket === null && host.slotType === slot && !host.owned && !host.sockets.length && !host.installed;
  }));
  if (hands.includes(-1)) return;
  const width = axes[hands[1]].length;
  const savings = gearNumbers(61,enchantPairTable(axes,cost,weaponScrollPower90),hands,axes[hands[0]].length*width);
  if (!savings.some(Boolean)) return;
  const [left,right] = hands.map(axis=>new Map(axes[axis].map((choice,i)=>[choice,i])));
  return { axis: Math.min(...hands), savings(selected: Choice[]) {
    const i = left.get(selected[hands[0]]), j = right.get(selected[hands[1]]);
    return i === undefined || j === undefined ? 0 : savings[i*width+j];
  }};
}

/** A source can never win a public comparison when three different original
 * finalist keys give its exact score and error at strictly smaller prices.
 * Equal-priced receipts still compete by their original physical hashes. */
export function midnightGemPrices(axes: Choice[][], slots: readonly EnhancementSlot[],
  cost: (id: number, quantity: number) => number | null, hasOtherProof: (choice: Choice) => boolean, mixed = false, includeWeaponSavings = false) {
  const positions = ["FINGER_1", "FINGER_2", "NECK"];
  const sockets = positions.map(position => axes.findIndex(choices => {
    const { slot, socket } = choices[0], host = slots[slot];
    return socket === 0 && host.slotType === position && host.owned && host.allowOwnedChanges &&
      Number.isSafeInteger(host.ownedItemId) && host.ownedItemId! > 0 &&
      host.sockets.length === 1 && host.sockets[0].type === "14";
  }));
  if (sockets.includes(-1)) return;
  const neck = axes[sockets[2]][0].slot;
  if (slots[neck].installed?.enchant) return;
  const neckEnchant = axes.findIndex(choices => choices[0].slot === neck && choices[0].socket === null);
  const ringSlots = sockets.slice(0, 2).map(axis => axes[axis][0].slot);
  const ringEnchants = axes.flatMap((choices, i) => choices[0].socket === null && ringSlots.includes(choices[0].slot) ? [i] : []);
  const axis = Math.min(...sockets, neckEnchant < 0 ? Infinity : neckEnchant);
  const mixedAxis = Math.min(axis, ...ringEnchants);
  // Every witness replaces the same three explicit socket edits. Other
  // positions may keep their original effect and quantity, even on a cut
  // covering an entire lower stride. Never borrow stock another axis can buy.
  const unavailable = new Set<number>();
  for (const [axis, choices] of axes.entries()) for (const choice of choices) {
    const e = choice.enhancement;
    if (!e) continue;
    if (!sockets.includes(axis) && !choice.retained) unavailable.add(e.consumableItemId);
    if (e.kind === "gem" && e.uniqueEquipped) unavailable.add(e.simulationId);
  }

  function multiUnitCost(id: number, quantity: number) {
    try { return cost(id, quantity) ?? Infinity; }
    catch (error) {
      // An unused extra unit can exceed the safe range even when one is
      // affordable. Such a witness can never fit any supported budget.
      if (error instanceof Error && error.message === "invalid_budget") return Infinity;
      throw error;
    }
  }
  // Preserve the host order and original catalog indices. The native index
  // owns the rating coordinates, duplicate keys and physical witness prices.
  const rows: number[] = [], sizes: number[] = [];
  for (const axis of sockets) {
    const start = rows.length;
    for (const [pos,choice] of axes[axis].entries()) {
      const e = choice.enhancement;
      if (!e || choice.retained || e.kind !== "gem" || e.simulationId !== e.consumableItemId ||
          e.profession || e.category || unavailable.has(e.simulationId)) continue;
      const gem = midnightGemRating90(e.simulationId);
      const ratings = gem?.ratings ?? (mixed ? combinedRingRatings90(0,e.simulationId) : undefined);
      if (ratings?.length !== 4) continue;
      const one = cost(e.simulationId,1);
      if (one === null) continue;
      rows.push(pos,e.simulationId,gem?.descriptionId ?? 0,...ratings,one,
        gem ? multiUnitCost(e.simulationId,2) : Infinity,gem ? multiUnitCost(e.simulationId,3) : Infinity,
        Number(hasOtherProof(choice)));
    }
    sizes.push((rows.length-start)/11);
  }
  const data = gearNumbers(62,new Float64Array(rows),[...sizes,Number(mixed)],3+8*rows.length/11);
  if (!data.length) return;
  let p = 3;
  const offers = sockets.map((axis,i)=>{
    const byChoice = new Map<Choice,number>();
    for (let j=0;j<data[i];j++,p+=8) byChoice.set(axes[axis][data[p]],j);
    return byChoice;
  });
  const weapons = includeWeaponSavings ? cheaperWeaponScrolls(axes,slots,multiUnitCost) : undefined;
  const thresholds = new Map<number,number>();
  let pairs: Float64Array | undefined;
  return {
    axis, weaponAxis: weapons?.axis,
    tiedGemOrders(indices: number[], needed: 2 | 3 = 3) {
      if (neckEnchant >= 0 && axes[neckEnchant][indices[neckEnchant]].enhancement) return;
      const a = offers[0].get(axes[sockets[0]][indices[sockets[0]]]);
      const b = offers[1].get(axes[sockets[1]][indices[sockets[1]]]);
      const c = offers[2].get(axes[sockets[2]][indices[sockets[2]]]);
      if (a === undefined || b === undefined || c === undefined) return;
      const matches = gearNumbers(65,data,[a,b,c,needed,0,0,0,0,0],15);
      if (!matches.length) return;
      const orders: number[][] = [];
      for (let i=0;i<matches.length;i+=3) {
        const other = indices.slice();
        for (let j=0;j<3;j++) other[sockets[j]] = matches[i+j];
        orders.push(other);
      }
      return orders;
    },
    cutAxis(selected: Choice[]) {
      if (neckEnchant >= 0 && selected[neckEnchant].enhancement) return;
      const a = offers[0].get(selected[sockets[0]]), b = offers[1].get(selected[sockets[1]]), c = offers[2].get(selected[sockets[2]]);
      if (a === undefined || b === undefined || c === undefined) return;
      const direct = ringEnchants.every(axis=>{
        const e = selected[axis].enhancement;
        return !e || isDirectRingEnchant(e.simulationId);
      });
      const source = gearNumbers(63,data,[a,b,c,Number(direct),axis,mixedAxis,0,0,0],15);
      if (!source.length) return;
      // Defer building the two-ring index until a certified triple is reached.
      pairs ??= gearNumbers(66,data,[],data.length+3*data[0]*data[1]);
      const [target,total,stride] = source;
      const known = thresholds.get(target);
      const [skip,third] = gearNumbers(64,pairs,[target,total,stride,weapons?.axis ?? -1,weapons?.savings(selected) ?? 0,known ?? NaN],2);
      if (known === undefined) {
        if (thresholds.size >= 4096) thresholds.clear();
        thresholds.set(target,third);
      }
      return skip < 0 ? undefined : skip;
    },
  };
}
