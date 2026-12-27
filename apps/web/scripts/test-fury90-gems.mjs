import assert from "node:assert/strict";
import test from "node:test";
import { verify } from "./replay-auction-fury90-gems.mjs";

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
