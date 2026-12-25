import { equipmentCompatibility, type GearLoadoutItem } from "./gearCompatibility";
import { auctionGearSlots } from "./auctionGearSelection";
import { auctionVariantChange } from "./auctionItemVariant";
import type { AuctionOffer } from "./auctionMarket";

export type TrialItem = GearLoadoutItem & { setId: number };
export type SetThreshold = readonly [pieces: number, spell: number, spec: number, tree: number];
export type SetRules = Readonly<Record<number, readonly SetThreshold[]>>;

// Count distinct IDs on the final loadout, after removals. Unknown rules
// and unresolved hero choices must not masquerade as an inactive set.
export function setState(items: readonly TrialItem[], spec: number, rules: SetRules, trees?: ReadonlySet<number>) {
  const members = new Map<number, Set<number>>();
  for (const { itemId, setId } of items) {
    if (!setId) continue;
    const ids = members.get(setId) ?? new Set<number>();
    ids.add(itemId);
    members.set(setId, ids);
  }
  const active = new Set<number>(),
    pending = new Set<number>();
  for (const [id, ids] of members) {
    const rows = rules[id];
    if (!rows?.length) {
      pending.add(id);
      continue;
    }
    for (const [pieces, spell, required, tree] of rows) {
      if (ids.size < pieces || (required && required !== spec)) continue;
      if (tree && !trees) {
        pending.add(id);
        continue;
      }
      if (!tree || trees?.has(tree)) active.add(spell);
    }
  }
  return { active, pending };
}

export function trialSlots(classId: number, specId: number) {
  const cache = new Map<string, readonly string[]>();
  return (itemClassId: number, itemSubclassId: number, inventoryType: number) => {
    const key = [itemClassId, itemSubclassId, inventoryType].join("/");
    let slots = cache.get(key);
    if (!slots) {
      slots = auctionGearSlots.filter(
        (slotType) =>
          !equipmentCompatibility({ classId, specId, slotType, itemClassId, itemSubclassId, inventoryType }),
      );
      cache.set(key, slots);
    }
    return slots;
  };
}

// A normalized auction key can group permutations of order-sensitive bonuses.
// Keep only exact requests, retaining every lot for later multi-slot purchases.
export function trialLots(
  change: ReturnType<typeof auctionVariantChange>,
  offers: readonly AuctionOffer[],
  budget: number,
) {
  const lots: AuctionOffer[] = [];
  let reordered = 0;
  for (const offer of offers) {
    if (
      offer.itemId !== change.itemId ||
      offer.contextId !== change.contextId ||
      offer.quantity < 1 ||
      !Number.isSafeInteger(offer.buyoutCopper) ||
      offer.buyoutCopper < 1 ||
      offer.buyoutCopper > budget
    )
      throw new Error("market_offer_mismatch");
    const actual = auctionVariantChange(offer, change.slot);
    if (
      actual.modifiers.length !== change.modifiers.length ||
      actual.modifiers.some((m, i) => m.type !== change.modifiers[i].type || m.value !== change.modifiers[i].value)
    )
      throw new Error("market_modifier_mismatch");
    if (actual.bonusIds.length !== change.bonusIds.length || actual.bonusIds.some((b, i) => b !== change.bonusIds[i])) {
      reordered++;
      continue;
    }
    lots.push(offer);
  }
  lots.sort((a, b) => a.buyoutCopper - b.buyoutCopper || a.auctionId - b.auctionId);
  return { lots, reordered };
}

export type PieceOffer = { item: TrialItem; key: string; auctionId: number; copper: number };

// A purchase may replace an existing member or force the off hand out.
// The actual number retained is known only after resolving the final gear.
export function setPurchaseSizes(base: readonly TrialItem[], setId: number, threshold: number) {
  if (!Number.isSafeInteger(threshold) || threshold < 1 || threshold > 16 || !Number.isSafeInteger(setId) || setId <= 0)
    throw new Error("invalid_threshold");
  const owned = new Set(base.filter((x) => x.setId === setId).map((x) => x.itemId)).size;
  if (owned >= threshold) return [0];
  return Array.from({ length: owned + 1 }, (_, i) => threshold - owned + i);
}

// Cheapest legal purchase of exactly count distinct pieces on one realm.
// Cost dominance is valid for this feasibility query only, never for DPS.
// Different variants of a given item/slot must have identical constraints.
export function cheapestThreshold(
  offers: readonly PieceOffer[],
  count: number,
  budget: number,
  legal: (pieces: readonly PieceOffer[]) => boolean,
) {
  if (!Number.isSafeInteger(count) || count < 1 || count > 16 || !Number.isSafeInteger(budget) || budget < 0)
    throw new Error("invalid_threshold");
  const bySlot = new Map<string, PieceOffer>();
  for (const offer of offers) {
    if (
      !offer.item.setId ||
      offer.item.setId !== offers[0].item.setId ||
      !Number.isSafeInteger(offer.copper) ||
      offer.copper <= 0
    )
      throw new Error("invalid_set_offer");
    const key = offer.item.itemId + "/" + offer.item.slotType;
    const old = bySlot.get(key);
    if (old) {
      const a = old.item,
        b = offer.item;
      if (
        a.inventoryType !== b.inventoryType ||
        a.itemSubclassId !== b.itemSubclassId ||
        a.uniqueEquipped !== b.uniqueEquipped ||
        a.limitCategoryId !== b.limitCategoryId ||
        a.limitQuantity !== b.limitQuantity
      )
        throw new Error("set_constraints_changed");
      if (old.copper < offer.copper || (old.copper === offer.copper && old.auctionId <= offer.auctionId)) continue;
    }
    bySlot.set(key, offer);
  }
  const rows = [...bySlot.values()].sort((a, b) => a.copper - b.copper || a.auctionId - b.auctionId);
  const selected: PieceOffer[] = [];
  let best: { total: number; pieces: PieceOffer[] } | undefined;
  function visit(start: number, total: number) {
    const left = count - selected.length;
    if (!left) {
      if (legal(selected)) best = { total, pieces: selected.slice() };
      return;
    }
    for (let i = start; i <= rows.length - left; i++) {
      const row = rows[i];
      const bound = total + left * row.copper;
      if (bound > budget || (best && bound >= best.total)) break;
      if (
        selected.some(
          (x) =>
            x.item.itemId === row.item.itemId || x.item.slotType === row.item.slotType || x.auctionId === row.auctionId,
        )
      )
        continue;
      selected.push(row);
      visit(i + 1, total + row.copper);
      selected.pop();
    }
  }
  visit(0, 0);
  return best;
}

// One offer per exact variant and slot, with the cheapest physical lot for
// that variant. A set threshold always requires different item IDs.
export function* thresholdCandidates(
  offers: readonly PieceOffer[],
  count: number,
  budget: number,
): Generator<PieceOffer[]> {
  if (!Number.isSafeInteger(count) || count <= 0 || count > 16 || !Number.isSafeInteger(budget) || budget < 0)
    throw new Error("invalid_threshold");
  const rows = [...offers].sort((a, b) => a.copper - b.copper || a.auctionId - b.auctionId);
  const keys = new Set<string>();
  for (const o of rows) {
    const key = JSON.stringify([o.item.slotType, o.key]);
    if (
      !o.item.setId ||
      o.item.setId !== rows[0].item.setId ||
      !Number.isSafeInteger(o.copper) ||
      o.copper <= 0 ||
      !o.key ||
      keys.has(key)
    )
      throw new Error("invalid_set_offer");
    keys.add(key);
  }
  const picks: PieceOffer[] = [];
  function* search(start: number, remaining: number): Generator<PieceOffer[]> {
    const left = count - picks.length;
    if (!left) {
      yield picks.slice();
      return;
    }
    for (let i = start; i <= rows.length - left; i++) {
      const next = rows[i];
      if (next.copper > Math.floor(remaining / left)) break;
      if (
        picks.some(
          (p) =>
            p.item.slotType === next.item.slotType ||
            p.item.itemId === next.item.itemId ||
            p.auctionId === next.auctionId,
        )
      )
        continue;
      picks.push(next);
      yield* search(i + 1, remaining - next.copper);
      picks.pop();
    }
  }
  yield* search(0, budget);
}
