import test from "node:test";
import assert from "node:assert/strict";
import { bill, resolveHost } from "../../../scripts/incoming-auction-fury90.mjs";

const prices = { 1: { ladder: [[10, 1],[25, 1]] }, 2: { ladder: [[12, 1]] } };
function pick(slot = "NECK", auction = 1, category = 0) {
  const slots = [slot === "NECK" ? "neck" : "finger1"];
  const gem = { kind: "gem", slots, category, item: 1 };
  const host = { entries: [gem, { kind: "enchant", slots, category: 0, item: 2 }] };
  return { slot, auction, price: 4, host, enhancements: [gem] };
}

test("reserve the realm lots and regional units under a single cap", () => {
  const parts = [pick(), pick("FINGER_1", 2)];
  parts[1].enhancements.push(parts[1].host.entries[1]);
  assert.deepEqual(bill(parts, prices, 55), { cost: 8, total: 55, consumables: [
    { itemId: 1, kind: "gem", quantity: 2, quotedCopper: 35 },
    { itemId: 2, kind: "enchant", quantity: 1, quotedCopper: 12 },
  ] });
  assert.equal(bill(parts, prices, 54), null);
  assert.equal(bill(parts, { ...prices, 1: { ladder: [[10, 1]] } }), null);
});

test("reject reused lots, slots, unique categories, sockets and incompatible hosts", () => {
  assert.equal(bill([pick(), pick("FINGER_1")], prices), null);
  assert.equal(bill([pick(), pick("NECK", 2)], prices), null);
  assert.equal(bill([pick("NECK", 1, 698), pick("FINGER_1", 2, 698)], prices), null);
  const a = pick();
  assert.equal(bill([{ ...a, enhancements: [...a.enhancements,...a.enhancements] }], prices), null);
  assert.equal(bill([{ ...a, enhancements: pick("FINGER_1", 2).enhancements }], prices), null);
});

test("incoming socket rules are checked on the actual item", () => {
  const p = { id: 1, item_class: 4, item_subclass: 0, inventory_type: 2, ilevel: 200,
    socket_bonus_id: 0, socket_colors: [7,0,0], gildra_no_item_effects: true };
  const host = value => resolveHost("NECK", { ...p, ...value }, {});
  assert.ok(host({}).coverage.some(r => r.kind === "gem" && r.eligible > 0));
  assert.ok(!host({ socket_colors:[0,0,0] }).coverage.some(r => r.kind === "gem"));
  assert.equal(host({ socket_bonus_id: 15 }).gap, "socketRules");
  assert.equal(host({ socket_colors:[7,7,0] }).gap, "socketRules");
  assert.equal(host({ gildra_no_item_effects:false }).gap, "effects");
});
