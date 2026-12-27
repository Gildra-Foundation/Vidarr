import assert from "node:assert/strict";
import { test } from "node:test";
import { input } from "../../../scripts/replay-auction-fury90.mjs";
import { checker } from "../../../scripts/verify-auction-fury90.mjs";
import { auctionVariantKey, auctionVariantChange } from "../../../lib/wow/auctionItemVariant.ts";
import { auctionGearSlots } from "../../../lib/wow/auctionGearSelection.ts";

function rings({ unique = false, price = 100 } = {}) {
  const market = { offers: [1, 2].map((auctionId) => ({
    auctionId, itemId: 240947, bonusIds: [4785, 12248], contextId: 13,
    modifiers: [], buyoutCopper: price, quantity: 1,
  })) };
  const host = market.offers[0];
  const key = auctionVariantKey(host);
  const c = {
    key, change: auctionVariantChange(host,"finger1"), level: 165,
    slots: ["FINGER_1", "FINGER_2"], lots: [[1,price,1],[2,price,1]],
    equip: { itemId: 240947, itemSubclassId: 0, inventoryType: 11, uniqueEquipped: unique },
  };
  const base = auctionGearSlots.map((slotType, i) => ({
    slotType, itemId: 300000 + i, inventoryType: slotType.endsWith("_HAND") ? 17 : 11,
    itemSubclassId: slotType.endsWith("_HAND") ? 8 : 0,
  }));
  const intake = { snapshot: "test", realm: 1925, candidates: [c], base };
  return {
    verify: checker(intake, market, {}),
    order: { snapshot:"test", realm:1925, cost:2*price, parts:[["FINGER_1",key,1,price],["FINGER_2",key,2,price]] },
    market,
  };
}

test("Slayer uses the Mag'har Horde mask", () => {
  assert.deepEqual([input.characterLevel,input.raceId,input.faction,input.specId],[90,36,"HORDE",72]);
});

test("stock and uniqueness both apply to simultaneous ring purchases", () => {
  const { verify, order } = rings();
  assert.equal(verify(order).cost,200);
  assert.throws(() => rings({unique:true}).verify(order),/unique_equipped_conflict/);
  order.parts[1][2]=1;
  assert.throws(() => verify(order),/lot reused/);
});

test("whole receipt is scoped to one snapshot and budget", () => {
  const { verify, order, market } = rings();
  assert.throws(() => verify({...order,snapshot:"other"}));
  assert.throws(() => verify({...order,cost:199}));
  const expensive = rings({price:7000000});
  assert.throws(() => expensive.verify(expensive.order),/invalid cost/);
  market.offers[0].bonusIds.reverse();
  assert.throws(() => verify(order),/raw variant changed/);
});
