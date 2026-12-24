import { test } from "node:test";
import assert from "node:assert/strict";
import { replayReceipt } from "../../../scripts/replay-auction-receipt.mjs";
import { auctionVariantKey } from "../../../lib/wow/auctionItemVariant.ts";

const item = { id: 21, bonus_lists: [7, 3], context: 5, modifiers: [{ type: 9, value: 80 }] };
const lot = { id: 11, item, quantity: 2, buyout: 90 };
const variantKey = auctionVariantKey({ itemId: 21, contextId: 5, bonusIds: [3, 7], modifiers: item.modifiers });
const purchases = ["FINGER_1", "FINGER_2"].map(slotType =>
  ({ slotType, itemId: 21, auctionId: 11, quantity: 2, variantKey, lotCostCopper: 90 }));
const consumables = [{ kind: "gem", itemId: 42, quantity: 3, quotedCopper: 24 }];
const result = { purchases, itemsCopper: 90, totalCopper: 114, enhancement: { configuration: { consumables } } };
const goods = [10, 4, 10].map((unit_price, i) => ({ id: i + 1, item: { id: 42 }, quantity: 1, unit_price }));
const run = (offer = lot, regional = goods) =>
  replayReceipt({ result, budgetCopper: 114 }, { auctions: [offer] }, { auctions: regional });

test("one whole lot plus three gems at two prices matches the receipt", () => {
  const report = run();
  assert.equal(report.exact, true);
  assert.deepEqual(report.rows.map(r => r.currentCopper), [90, 24]);
  assert.equal(run({ ...lot, buyout: 91 }).budgetStatus, "over");
  assert.equal(run(lot, goods.slice(1)).remainingCopper, null);
});

test("equal totals cannot hide price or variant drift", () => {
  const shifted = run({ ...lot, buyout: 89 }, goods.map((g, i) => i ? g : { ...g, unit_price: 11 }));
  assert.equal(shifted.remainingCopper, 114);
  assert.equal(shifted.exact, false);
  assert.equal(run({ ...lot, item: { ...item, modifiers: [] } }).rows[0].status, "changed");
  assert.equal(run({ ...lot, quantity: 1 }).rows[0].status, "changed");
  assert.equal(run({ ...lot, id: 12 }).rows[0].status, "missing");
});
