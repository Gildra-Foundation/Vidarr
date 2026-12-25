import assert from "node:assert/strict";
import {
  setPurchaseSizes,
  thresholdCandidates,
  cheapestThreshold,
  setState,
} from "../lib/wow/auctionEquipmentTrial.ts";
import { resolveEquipment } from "../lib/wow/gearCompatibility.ts";
import { auctionGearSlots } from "../lib/wow/auctionGearSelection.ts";

// Exhaust all distinct item and slot tuples for the native comparison.
// Prices are compared at fixed IDs. Each piece consumes a distinct lot.
function exhaustive(offers, count, budget, legal) {
  const axes = new Map();
  for (const x of offers) {
    if (!axes.has(x.item.itemId)) axes.set(x.item.itemId, new Map());
    const slots = axes.get(x.item.itemId);
    const other = slots.get(x.item.slotType);
    if (!other || x.copper < other.copper || (x.copper === other.copper && x.auctionId < other.auctionId))
      slots.set(x.item.slotType, x);
  }
  const rows = [...axes.values()];
  let best;
  function search(i, picks, total) {
    if (picks.length === count) {
      if (total <= budget && legal(picks) && (!best || total < best.total)) best = { total, pieces: picks };
      return;
    }
    if (rows.length - i < count - picks.length) return;
    search(i + 1, picks, total);
    for (const row of rows[i].values()) {
      if (!picks.some((p) => p.item.slotType === row.item.slotType || p.auctionId === row.auctionId))
        search(i + 1, [...picks, row], total + row.copper);
    }
  }
  search(0, [], 0);
  return best;
}

// Independent enumeration by slot, without sorting or price bounds.
function* exhaustiveCandidates(offers, count, budget) {
  const axes = new Map();
  for (const x of offers) {
    if (!axes.has(x.item.slotType)) axes.set(x.item.slotType, []);
    axes.get(x.item.slotType).push(x);
  }
  const slots = [...axes.values()];
  function* visit(index, picks) {
    if (picks.length === count) {
      if (picks.reduce((n, x) => n + x.copper, 0) <= budget) yield picks;
      return;
    }
    if (slots.length - index < count - picks.length) return;
    yield* visit(index + 1, picks);
    for (const x of slots[index]) {
      if (!picks.some((p) => p.item.itemId === x.item.itemId || p.auctionId === x.auctionId))
        yield* visit(index + 1, [...picks, x]);
    }
  }
  yield* visit(0, []);
}

export function thresholdReceipts({ name, actor, base, budget, market, rules, native, emit }) {
  const before = setState(base, actor.id, rules);
  const solve = native ? exhaustive : cheapestThreshold;
  const receipts = [];
  for (const [realm, sets] of market)
    for (const [setId, offers] of sets) {
      const owned = base.some((x) => x.setId === setId);
      const legal = (picks, count) => {
        try {
          const { final } = resolveEquipment(
            base,
            picks.map((p) => p.item),
            actor.id,
            auctionGearSlots,
          );
          if (!owned) return true;
          return new Set(final.filter((x) => x.setId === setId).map((x) => x.itemId)).size === count;
        } catch (e) {
          if (
            ["unique_equipped_conflict", "two_hand_offhand_conflict", "offhand_weapon_not_supported"].includes(
              e.message,
            )
          )
            return false;
          throw e;
        }
      };
      for (const [count, spell, spec, tree] of rules[setId]) {
        assert.equal(tree, 0);
        if (spec && spec !== actor.id) continue;
        const sizes = setPurchaseSizes(base, setId, count);
        const eligible = (picks) => legal(picks, count);
        let solution;
        for (const size of sizes) {
          const candidate = size === 0 ? { total: 0, pieces: [] } : solve(offers, size, budget, eligible);
          if (candidate && (!solution || candidate.total < solution.total)) solution = candidate;
        }
        const row = {
          name,
          realm,
          setId,
          count,
          spell,
          total: null,
          ...(actor.donor ? { metadataOnly: true, donor: actor.donor } : {}),
        };
        function describe(pieces, total) {
          assert.equal(new Set(pieces.map((p) => p.auctionId)).size, pieces.length);
          assert.ok(sizes.includes(pieces.length));
          assert.equal(
            total,
            pieces.reduce((a, p) => a + p.copper, 0),
          );
          const { final } = resolveEquipment(
            base,
            pieces.map((p) => p.item),
            actor.id,
            auctionGearSlots,
          );
          const after = setState(final, actor.id, rules);
          const retained = new Set(
            final
              .filter((x) => x.setId === setId && !pieces.some((p) => p.item.slotType === x.slotType))
              .map((x) => x.itemId),
          );
          const purchased = new Set(pieces.map((p) => p.item.itemId));
          for (const id of purchased) retained.delete(id);
          if (pieces.length) assert.equal(retained.size + pieces.length, count);
          assert.ok(after.active.has(spell) && !after.pending.size);
          return {
            ...row,
            ...(owned ? { retainedIds: [...retained] } : {}),
            total,
            purchases: pieces.map((p) => [p.item.slotType, p.item.itemId, p.key, p.auctionId, p.copper]),
            lost: [...before.active].filter((id) => !after.active.has(id)),
            gained: [...after.active].filter((id) => !before.active.has(id)),
          };
        }
        if (solution) Object.assign(row, describe(solution.pieces, solution.total));
        if (emit && sizes[0] > 0) {
          const enumerate = native ? exhaustiveCandidates : thresholdCandidates;
          let minimum = null;
          for (const size of sizes)
            for (const pieces of enumerate(offers, size, budget)) {
              if (!eligible(pieces)) continue;
              const total = pieces.reduce((s, p) => s + p.copper, 0);
              minimum = minimum === null ? total : Math.min(minimum, total);
              pieces.sort((a, b) => a.item.slotType.localeCompare(b.item.slotType));
              emit({ ...describe(pieces, total), modelWarning: "set_bonus_unmodeled" });
            }
          assert.equal(minimum, row.total);
        }
        receipts.push(row);
      }
    }
  return receipts;
}

// Replay a minimum-cost purchase in stages. The first lot leaves the
// market and the second search has only the remaining copper.
export function checkStagedPurchase({ name, actor, base, budget, market, rules }, row) {
  const { realm, setId, count, spell, purchases } = row;
  const offers = market.get(realm).get(setId);
  let checked = 0;
  for (const [slot, id, key, auctionId, copper] of purchases) {
    const first = offers.find(
      (x) => x.item.itemId === id && x.item.slotType === slot && x.key === key && x.auctionId === auctionId,
    );
    assert.equal(first.copper, copper);
    const { final } = resolveEquipment(base, [first.item], actor.id, auctionGearSlots);
    const rest = offers.filter((x) => x.auctionId !== auctionId);
    const request = {
      name,
      actor,
      base: final,
      budget: budget - copper,
      market: new Map([[realm, new Map([[setId, rest]])]]),
      rules: { ...rules, [setId]: rules[setId].filter(([n, s]) => n === count && s === spell) },
    };
    for (const native of [false, true]) {
      const [next] = thresholdReceipts({ ...request, native });
      assert.equal(next.total, row.total - copper);
      assert.ok(next.retainedIds.includes(id));
      assert.ok(!next.purchases.some((p) => p[3] === auctionId));
      assert.equal(next.purchases.length, count - 1);
    }
    checked++;
  }
  return checked;
}
