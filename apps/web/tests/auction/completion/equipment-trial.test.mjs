import assert from "node:assert/strict";
import { test } from "node:test";
import { setState, trialSlots, trialLots } from "../../../lib/wow/auctionEquipmentTrial.ts";
import { auctionVariantChange } from "../../../lib/wow/auctionItemVariant.ts";

test("set thresholds follow the surviving distinct pieces and specialization", () => {
  const items = [1, 1, 2, 3].map((itemId) => ({ itemId, setId: 1 }));
  const rules = {
    1: [
      [2, 42, 72, 0],
      [2, 43, 71, 0],
      [4, 44, 72, 0],
      [3, 45, 0, 9],
    ],
  };
  assert.deepEqual(setState(items, 72, rules), { active: new Set([42]), pending: new Set([1]) });
  assert.deepEqual([...setState(items, 72, rules, new Set([9])).active], [42, 45]);
  assert.deepEqual([...setState(items.slice(0, 2), 72, rules).active], []);
  assert.deepEqual([...setState(items, 72, {}).pending], [1]);
});
test("real gear-core routes two-handed axes for Fury and Arms separately", () => {
  assert.deepEqual(trialSlots(1, 72)(2, 1, 17), ["MAIN_HAND", "OFF_HAND"]);
  assert.deepEqual(trialSlots(1, 71)(2, 1, 17), ["MAIN_HAND"]);
  assert.deepEqual(trialSlots(1, 71)(4, 0, 11), ["FINGER_1", "FINGER_2"]);
});
test("keep exact lots in price order and separate bonus permutations", () => {
  const offer = {
    auctionId: 4,
    itemId: 10,
    quantity: 1,
    contextId: 0,
    bonusIds: [1, 2],
    modifiers: [],
    buyoutCopper: 5,
  };
  const change = auctionVariantChange(offer, "head");
  const { lots, reordered } = trialLots(
    change,
    [offer, { ...offer, auctionId: 3, buyoutCopper: 4 }, { ...offer, auctionId: 2, bonusIds: [2, 1] }],
    5,
  );
  assert.equal(reordered, 1);
  assert.deepEqual(
    lots.map((x) => x.auctionId),
    [3, 4],
  );
  assert.throws(() => trialLots(change, [offer], 4), /market_offer/);
});

import { cheapestThreshold } from "../../../lib/wow/auctionEquipmentTrial.ts";
test("budget search skips duplicate IDs, occupied slots and cheaper incompatible purchases", () => {
  const piece = (itemId, slotType, copper, auctionId) => ({ item: { itemId, slotType, setId: 1 }, auctionId, copper });
  const rows = [
    piece(1, "a", 2, 4),
    piece(1, "a", 1, 5),
    piece(1, "b", 1, 5),
    piece(2, "a", 3, 6),
    piece(3, "c", 5, 7),
  ];
  const legal = (picks) => !picks.some((x) => x.item.itemId === 2);
  assert.equal(cheapestThreshold(rows, 2, 5, legal), undefined);
  assert.equal(cheapestThreshold(rows, 2, 6, legal).total, 6);
  assert.equal(cheapestThreshold(rows, 3, 9, () => true).total, 9);
  assert.equal(
    cheapestThreshold(rows, 4, 50, () => true),
    undefined,
  );
});

import { thresholdCandidates } from "../../../lib/wow/auctionEquipmentTrial.ts";
test("DPS trials retain variants, slot swaps, price ties and dearer affordable configurations", () => {
  const rows = [];
  for (const slotType of ["FINGER_1", "FINGER_2"])
    for (const [itemId, key, auctionId, copper] of [
      [1, "a", 1, 5],
      [1, "b", 2, 5],
      [1, "c", 3, 6],
      [1, "d", 4, 7],
      [2, "e", 5, 5],
    ]) {
      rows.push({ item: { slotType, itemId, setId: 1 }, key, auctionId, copper });
    }
  const combos = [...thresholdCandidates(rows, 2, 11)];
  assert.equal(combos.length, 6);
  assert.deepEqual(
    combos
      .map((c) =>
        c
          .sort((a, b) => a.item.slotType.localeCompare(b.item.slotType))
          .map((x) => x.key)
          .join(""),
      )
      .sort(),
    ["ae", "be", "ce", "ea", "eb", "ec"],
  );
  assert.throws(() => [...thresholdCandidates([...rows, rows[0]], 2, 10)], /invalid_set_offer/);
});

import { thresholdReceipts } from "../../../scripts/auction-trial-sets.mjs";
import { setPurchaseSizes } from "../../../lib/wow/auctionEquipmentTrial.ts";

const piece = (itemId, slotType, inventoryType) => ({ itemId, slotType, inventoryType, itemSubclassId: 4, setId: 1 });
function solveOwned(base, items, native, budget = 10) {
  const candidates = [];
  const offers = items.map(([item, copper], i) => ({ item, copper, auctionId: i + 1, key: "k" + i }));
  const [receipt] = thresholdReceipts({
    name: "test.arms-warrior",
    actor: { id: 71 },
    base,
    budget,
    market: new Map([[1, new Map([[1, offers]])]]),
    rules: { 1: [[2, 42, 71, 0]] },
    native,
    emit: (r) => candidates.push(r),
  });
  return { receipt, candidates };
}
test("a retained piece can complete a set but a replaced piece cannot", () => {
  const base = [piece(1, "HEAD", 1)];
  const items = [
    [piece(2, "HEAD", 1), 1],
    [piece(3, "HANDS", 10), 4],
  ];
  for (const native of [true, false]) {
    const { receipt, candidates } = solveOwned(base, items, native);
    assert.equal(receipt.total, 4);
    assert.deepEqual(receipt.retainedIds, [1]);
    assert.deepEqual(receipt.gained, [42]);
    assert.deepEqual(candidates.map((x) => x.total).sort(), [4, 5]);
    assert.deepEqual(candidates.find((x) => x.total === 5).retainedIds, []);
    assert.equal(solveOwned(base, items, native, 3).receipt.total, null);
  }
});
test("owned duplicates count once and active thresholds need no purchase", () => {
  const base = [piece(1, "FINGER_1", 11), piece(1, "FINGER_2", 11)];
  assert.deepEqual(setPurchaseSizes(base, 1, 2), [1, 2]);
  base.push(piece(3, "HEAD", 1));
  for (const native of [true, false]) {
    const { receipt, candidates } = solveOwned(base, [[piece(2, "HANDS", 10), 1]], native);
    assert.equal(receipt.total, 0);
    assert.deepEqual(receipt.purchases, []);
    assert.deepEqual(receipt.gained, []);
    assert.deepEqual(candidates, []);
  }
});
test("two-handed weapon removes the owned offhand before counting the bonus", () => {
  const base = [piece(1, "OFF_HAND", 14)];
  const items = [
    [{ ...piece(2, "MAIN_HAND", 17), itemSubclassId: 1 }, 2],
    [piece(3, "HANDS", 10), 3],
  ];
  for (const native of [true, false]) {
    const { receipt, candidates } = solveOwned(base, items, native);
    assert.equal(receipt.total, 3);
    assert.deepEqual(candidates.map((x) => x.total).sort(), [3, 5]);
  }
});
