import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { verifyJoint } from "../../../scripts/replay-auction-fury-joint.mjs";
import { test } from "node:test";
import { furyReceiptChecker } from "../../../scripts/replay-auction-fury-receipts.mjs";
import { auctionVariantKey, auctionVariantChange } from "../../../lib/wow/auctionItemVariant.ts";

// Two otherwise identical copies of a crafted M66 ring on a small synthetic market.
function fixture({ unique = true, requiredLevel = 81, stock = 1, price = 600, category = 0 } = {}) {
  const ring = {
    itemId: 240947,
    bonusIds: [4785, 12248, 12249, 12493],
    contextId: 13,
    modifiers: [
      { type: 28, value: 3615 },
      { type: 29, value: 36 },
      { type: 30, value: 40 },
    ],
    quantity: 1,
    buyoutCopper: price,
  };
  const key = auctionVariantKey(ring);
  const market = {
    connectedRealmId: 1925,
    offers: [
      { ...ring, auctionId: 1 },
      { ...ring, auctionId: 2 },
    ],
  };
  const prices = { 240892: { ladder: stock ? [[50, stock]] : [] } };
  const record = {
    externalId: 240947,
    tooltip: { blocks: [{ type: "provenance", build: "12.1.0.69587" }] },
    payload: {
      AllowableClass: -1,
      AllowableRaces_0: -1,
      AllowableRaces_1: -1,
      RequiredSkill: 0,
      RequiredSkillRank: 0,
      RequiredAbility: 0,
      MinFactionID: 0,
      RequiredHoliday: 0,
      Flags_0: unique ? 524288 : 0,
      Flags_1: 24576,
      LimitCategory: category,
      ItemSet: 0,
      ExpansionID: 11,
      InventoryType: 11,
      ItemClass: 4,
      ItemSubClass: 0,
    },
  };
  const variant = {
    key,
    change: auctionVariantChange(ring, "finger1"),
    engine: "SimulationCraft 1210-01 · 18428cd",
    metadataVersion: 3,
    enhancements: {
      status: "verified",
      socketColors: [14, 0, 0],
      socketCount: 1,
      socketBonusId: 0,
      requiredProfessionId: 0,
      requiredProfessionRank: 0,
    },
    itemId: 240947,
    itemLevel: 165,
    requiredLevel,
    inventoryType: 11,
    itemClassId: 4,
    itemSubclassId: 0,
    uniqueEquipped: unique,
    setId: 0,
    nativeNoItemEffects: true,
  };
  const check = furyReceiptChecker(market, prices, new Map([[ring.itemId, record]]), new Map([[key, variant]]));
  const parts = [
    ["FINGER_1", key, 1, price, 240947],
    ["FINGER_2", key, 2, price, 240947],
  ];
  const commands = [1, 2].map(
    (n) =>
      "finger" +
      n +
      "=gildra_candidate,id=240947,source=local,context=13,content_tuning=3615,crafted_stats=36/40,bonus_id=4785/12248/12249/12493",
  );
  const pair = { realm: 1925, kind: "pair", parts, commands, cost: price * 2 };
  const gem = {
    realm: 1925,
    kind: "gem",
    parts: [parts[0]],
    commands: [commands[0] + ",gem_id=240892"],
    cost: price + 50,
    consumable: {
      realm: 1925,
      kind: "gem",
      slot: "FINGER_1",
      key,
      auctionId: 1,
      hostPrice: price,
      itemId: 240892,
      simulationId: 240892,
      socket: 0,
      sockets: 1,
      restricted: false,
      price: 50,
    },
  };
  return { check, pair, gem, market, prices, record, variant };
}

test("resolve both slots together, even when each ring alone is legal", () => {
  const { check, pair, gem } = fixture();
  assert.equal(check(gem).cost, 650);
  assert.throws(() => check(pair), /unique_equipped_conflict/);
  const ordinary = fixture({ unique: false });
  assert.equal(ordinary.check(ordinary.pair).cost, 1200);
});

test("cannot spend a lot twice, swap on another realm or overrun the budget", () => {
  const { check, pair } = fixture({ unique: false });
  assert.throws(() => check({ ...pair, realm: 11 }));
  pair.parts[1][2] = 1;
  assert.throws(() => check(pair), /invalid_receipt/);
  const expensive = fixture({ unique: false, price: 6300000 });
  assert.throws(() => expensive.check(expensive.pair), /invalid_receipt/);
});

test("recheck the exact regional price, stock and host requirements", () => {
  const { gem } = fixture();
  assert.throws(() => fixture({ stock: 0 }).check(gem), /stale price or stock/);
  assert.throws(() => fixture({ price: 700 }).check(gem), /stale price or stock/);
  assert.throws(() => fixture({ requiredLevel: 91 }).check(gem), /item_variant_unverified/);
  assert.throws(() => fixture({ category: 99999999 }).check(gem));
});

test("reject a socket mismatch, changed command or mismatched consumable", () => {
  const { check, gem } = fixture();
  assert.throws(
    () => check({ ...gem, commands: [gem.commands[0].replace("36/40", "40/36")] }),
    /wrong simulated change/,
  );
  for (const field of [{ socket: 1 }, { simulationId: 240900 }, { auctionId: 2 }, { itemId: 240900 }]) {
    assert.throws(() => check({ ...gem, consumable: { ...gem.consumable, ...field } }));
  }
});

test("joint purchases require 3-16 distinct slots and no consumable", () => {
  const { check, pair, gem } = fixture({ unique: false });
  const joint = { ...pair, kind: "joint" };
  assert.throws(() => check(joint), /3-16 changes/);
  assert.throws(() => check({ ...joint, parts: Array(17).fill(pair.parts[0]) }), /3-16 changes/);
  joint.parts = [...pair.parts, pair.parts[0]];
  assert.throws(() => check(joint), /duplicate slot/);
  assert.throws(() => check({ ...joint, consumable: gem.consumable }), /no consumables/);
});

test("replay an exact three-slot purchase and bind its raw JSONL line to the ordered verdict", () => {
  const { market, prices, record, variant, pair } = fixture({ unique: false });
  const neck = { ...market.offers[0], itemId: 240948, auctionId: 3 };
  market.offers.push(neck);
  const key = auctionVariantKey(neck);
  const records = new Map([
    [record.externalId, record],
    [neck.itemId, { ...record, externalId: neck.itemId, payload: { ...record.payload, InventoryType: 2 } }],
  ]);
  const native = new Map();
  const answers = new Map();
  for (const v of [
    variant,
    { ...variant, key, change: auctionVariantChange(neck, "neck"), itemId: neck.itemId, inventoryType: 2 },
  ]) {
    const stats = Array(46).fill(0);
    native.set(v.key, { ...v, quality: 2, appliedStatsV1: stats });
    answers.set(
      "fixture.fury-warrior/" + v.key,
      ["stats", 165, 81, 2, 4, 0, v.inventoryType, 0, ...stats, "gear", 0, 0, 0, 0, 14, 0, 0, 1].map(String),
    );
  }
  const joint = {
    ...pair,
    kind: "joint",
    cost: 1800,
    parts: [...pair.parts, ["NECK", key, neck.auctionId, 600, neck.itemId]],
    commands: [...pair.commands, pair.commands[0].replace("finger1", "neck").replace("240947", "240948")],
  };
  const replay = (...lines) => verifyJoint(lines, [{ snapshot: "fixture", market, prices, records, native }], answers);
  const raw = "  " + JSON.stringify(joint);
  const [result, second] = replay(raw, JSON.stringify(pair));
  assert.equal(result.receipt, hash("sha256", raw));
  assert.deepEqual(result.levels, [165, 165, 165]);
  assert.ok(result.priceVerified && result.compatible);
  assert.equal(result.cost, 1800);
  assert.equal(second.index, 1);
  assert.throws(() => replay(JSON.stringify({ ...joint, cost: 1799 })), /receipt\[0\]/);
  assert.throws(() => replay(JSON.stringify({ ...joint, realm: 11 })), /unknown realm/);
  assert.throws(
    () => replay(JSON.stringify({ ...joint, commands: [...joint.commands].reverse() })),
    /wrong simulated change/,
  );
});
