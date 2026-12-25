import assert from "node:assert/strict";
import { cheapestThreshold, setState } from "../lib/wow/auctionEquipmentTrial.ts";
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

export function thresholdReceipts({ name, actor, base, budget, market, rules, native }) {
  const before = setState(base, actor.id, rules);
  const solve = native ? exhaustive : cheapestThreshold;
  const receipts = [];
  for (const [realm, sets] of market)
    for (const [setId, offers] of sets) {
      assert.ok(!base.some((x) => x.setId === setId), "requires existing set member accounting");
      const legal = (picks) => {
        try {
          resolveEquipment(
            base,
            picks.map((p) => p.item),
            actor.id,
            auctionGearSlots,
          );
          return true;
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
        const solution = solve(offers, count, budget, legal);
        const row = { name, realm, setId, count, spell, total: null };
        if (solution) {
          const { total, pieces } = solution;
          assert.equal(new Set(pieces.map((p) => p.auctionId)).size, count);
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
          assert.ok(after.active.has(spell) && !after.pending.size);
          Object.assign(row, {
            total,
            purchases: pieces.map((p) => [p.item.slotType, p.item.itemId, p.key, p.auctionId, p.copper]),
            lost: [...before.active].filter((id) => !after.active.has(id)),
            gained: [...after.active].filter((id) => !before.active.has(id)),
          });
        }
        receipts.push(row);
      }
    }
  return receipts;
}
