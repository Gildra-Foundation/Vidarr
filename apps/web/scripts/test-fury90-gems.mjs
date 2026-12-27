import assert from "node:assert/strict";
import test from "node:test";
import { verify } from "./replay-auction-fury90-gems.mjs";
import { replay } from "./verify-auction-fury90-gems.mjs";

test("regional gem receipts charge all tiers and prevent duplicate or ineligible hosts", () => {
  const entries = [{ kind: "gem", id: 240874, item: 240874, slots: ["neck", "finger1", "finger2"] }];
  const prices = { 240874: { ladder: [[10, 1], [15, 1]] } };
  const parts = ["neck", "finger1", "finger2"].map((slot) => [slot, "gem", 240874, 240874]);
  const check = (v, cost) => verify({ entries }, prices, { cost, parts: v });
  check(parts.slice(0, 2), 25);
  assert.throws(() => check(parts.slice(0, 2), 20));
  assert.throws(() => check(parts, 40));
  assert.throws(() => check([parts[0], parts[0]], 25));
  assert.throws(() => check([["head", "gem", 240874, 240874]], 10));
  entries[0].category = 698;
  assert.throws(() => check(parts.slice(0, 2), 25));
});

test("joint replay checks the combined budget, retained hosts and exact combat commands", () => {
  const gear = { neck: { name: "necklace", encoded_item: "necklace,id=273781,bonus_id=6652" } };
  const goods = { entries: [{ kind: "gem", id: 240983, item: 240983, slots: ["neck"], category: 698 }] };
  const changes = new Map([["key", { itemId: 4561, contextId: 22, modifiers: [], bonusIds: [] }]]);
  const prices = { 240983: { ladder: [[100, 1]] } };
  const plan = {
    snapshot: "test", realm: 1, parts: [["MAIN_HAND","key",2,123]], cost: 123,
    total: 223, enhancements: [["NECK","gem",240983,240983]],
    commands: ["main_hand=gildra_candidate,id=4561,source=local,context=22", "neck=,id=273781,bonus_id=6652,gem_id=240983"],
  };
  const check = (row) => replay(row, gear, changes, goods, prices, (r) => ({ cost:r.cost }));
  check(plan);
  assert.throws(() => check({ ...plan, total:222 }));
  assert.throws(() => check({ ...plan, total:12500001 }));
  assert.throws(() => check({ ...plan, commands:plan.commands.slice(1) }));
  assert.throws(() => check({ ...plan, parts:[["NECK","key",2,123]] }), /host replaced/);
});
