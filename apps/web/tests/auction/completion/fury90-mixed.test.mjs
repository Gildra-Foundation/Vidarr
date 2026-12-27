import test from "node:test";
import assert from "node:assert/strict";
import { catalog, checkMixed } from "../../../scripts/mixed-auction-fury90.mjs";
import { auctionVariantKey, auctionVariantChange } from "../../../lib/wow/auctionItemVariant.ts";
import { auctionGearSlots } from "../../../lib/wow/auctionGearSelection.ts";
import { checker } from "../../../scripts/verify-auction-fury90.mjs";
import { receiptChecker } from "../../../scripts/replay-auction-receipt.mjs";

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

function mixed() {
  const snapshot = "eu", realm = 1;
  const host = { auctionId:7, itemId:240947, bonusIds:[4785,12248], contextId:13,
    modifiers:[], buyoutCopper:100, quantity:1 };
  const key = auctionVariantKey(host);
  const c = { key, change:auctionVariantChange(host,"finger1"), level:165,
    slots:["FINGER_1","FINGER_2"], lots:[[7,100,1]],
    equip:{ itemId:240947, itemSubclassId:0, inventoryType:11, uniqueEquipped:false } };
  const base = auctionGearSlots.map((slotType, i) => ({
    slotType, itemId:300000 + i, inventoryType:slotType.endsWith("_HAND") ? 17 : 11,
    itemSubclassId:slotType.endsWith("_HAND") ? 8 : 0,
  }));
  const prices = { 240874:{ ladder:[[10,1],[25,1]] }, 243984:{ ladder:[[4,1]] } };
  const gem = { kind:"gem", id:240874, item:240874, category:0 };
  const scroll = { kind:"enchant", id:7994, item:243984, slots:["finger2"], category:0 };
  const ctx = {
    prices, gear:{ neck:{ name:"chain", encoded_item:"chain,id=273781,bonus_id=6652" } },
    retained:{ entries:[{ ...gem, slots:["neck","finger2"] }] },
    incoming:() => ({ entries:[{ ...gem, slots:["finger2"] },scroll] }),
    candidate:new Map([[key,c]]),
    equipment:checker({ snapshot, realm, base, candidates:[c] }, { offers:[host] }, prices),
    receipt:receiptChecker([host],prices),
  };
  const plan = {
    snapshot, realm, cost:100, total:139, parts:[["FINGER_2",key,7,100]],
    enhancements:[["NECK","gem",240874,240874],["FINGER_2","gem",240874,240874],["FINGER_2","enchant",7994,243984]],
    commands:["finger2=gildra_candidate,id=240947,source=local,context=13,bonus_id=4785/12248,gem_id=240874,enchant_id=7994",
      "neck=,id=273781,bonus_id=6652,gem_id=240874"],
  };
  return { ctx, plan };
}

test("one lot, both hosts and both units are purchased under the same cap", () => {
  const { ctx, plan } = mixed();
  checkMixed(plan, ctx);
  for (const changes of [
    { cost:99 }, { total:124 }, { total:12500001 }, { realm:2 },
    { commands:plan.commands.slice(1) }, { enhancements:plan.enhancements.slice(0,1) },
    { parts:[["FINGER_2",plan.parts[0][1],8,100]] },
  ]) assert.throws(() => checkMixed({ ...plan,...changes },ctx));
  ctx.prices[240874].ladder.pop();
  assert.throws(() => checkMixed(plan,ctx));
});

test("old host permissions cannot authorize a replacement or evade a shared category", () => {
  const { ctx, plan } = mixed();
  assert.throws(() => checkMixed(plan,{ ...ctx, incoming:() => ({ gap:"effects" }) }), /final host/);
  const updated = ctx.incoming();
  ctx.retained.entries[0].category = updated.entries[0].category = 698;
  assert.throws(() => checkMixed(plan,{ ...ctx, incoming:() => updated }));
});
