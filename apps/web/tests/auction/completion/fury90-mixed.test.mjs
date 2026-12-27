import test from "node:test";
import assert from "node:assert/strict";
import { catalog } from "../../../scripts/mixed-auction-fury90.mjs";

function product(itemId, colors, extra = {}) {
  const change = { slot: "neck", itemId };
  const item = { id: itemId, item_class: 4, item_subclass: 0, inventory_type: 2, ilevel: 200,
    socket_bonus_id: 0, socket_colors: colors, gildra_no_item_effects: true, ...extra };
  return {
    entry: [JSON.stringify(change), item],
    candidate: { change, key: "key" + itemId, slots:["NECK"], level:200 },
  };
}

test("equal choices share a group, while distinct tiers, hosts and gaps remain scoped", () => {
  const products = [
    product(1,[7,0,0]), product(2,[7,0,0]), product(3,[0,0,0]),
    product(4,[7,7,0]), product(5,[7,0,0],{ gildra_no_item_effects:false }),
  ];
  const items = new Map(products.map(p => p.entry));
  const candidates = products.map(p => p.candidate);
  const scope = (realm, price) => ({
    row: { snapshot:"s" + price, realm, candidates },
    source: { prices:{ 240874:{ ladder:[[10,1],[price,1]] } } },
  });
  const result = catalog(items, [scope(1,20),scope(2,20),scope(1,30)]);
  assert.equal(result.groups.length, 3);
  assert.deepEqual(result.groups.map(g => g.entries[0]?.units), [[10,30,null],undefined,[10,40,null]]);
  assert.deepEqual(result.markets[0].hosts, [["NECK","key1",0],["NECK","key2",0],["NECK","key3",1]]);
  assert.deepEqual(result.markets[1].hosts, result.markets[0].hosts);
  assert.equal(result.markets[2].hosts[0][2], 2);
  assert.deepEqual(result.markets[0].gaps, [["NECK","key4","socketRules"],["NECK","key5","effects"]]);
  candidates[0].level++;
  assert.throws(() => catalog(items,[scope(1,20)]));
});
