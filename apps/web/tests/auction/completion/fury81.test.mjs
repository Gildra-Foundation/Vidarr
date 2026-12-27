import assert from "node:assert/strict";
import { test } from "node:test";
import { input, budget, slotName } from "../../../scripts/replay-auction-fury81.mjs";
import { challengers, combinations, leaders } from "../../../scripts/verify-auction-fury81.mjs";

test("the anonymized character does not inherit the control dwarf's restrictions", () => {
  assert.deepEqual([input.characterLevel, input.raceId, input.faction, input.specId], [81, 10, "HORDE", 72]);
  assert.equal(slotName("FINGER_2"), "finger2");
  assert.equal(slotName("MAIN_HAND"), "main_hand");
});

test("representatives include a cheaper upgrade and the least expensive highest level", () => {
  const items = [
    { auction: 1, price: 8, level: 178 },
    { auction: 2, price: 6, level: 178 },
    { auction: 3, price: 4, level: 165 },
  ];
  assert.deepEqual(leaders(items), [items[1], items[2]]);
  assert.deepEqual(leaders(items.slice(0, 2)), [items[1]]);
  assert.deepEqual(leaders([]), []);
});

test("the second ring cannot consume its partner's auction or overspend the shared budget", () => {
  const ring = { auction: 1, price: budget - 5 };
  const cheap = { auction: 2, price: 5 };
  const over = { auction: 3, price: 6 };
  const pairs = [...combinations([[ring], [ring, cheap, over]])].filter((r) => r.length === 2);
  assert.deepEqual(pairs, [[ring, cheap]]);
});

test("every challenger can join a legal basket without combining two challenger slots", () => {
  const lots = [1, 2, 3, 4].map((auction) => ({ auction, price: auction, level: 130 }));
  const rows = [...challengers([lots.slice(0, 2), lots.slice(2)])];
  assert.deepEqual(
    rows.map((row) => row.map((item) => item.auction)),
    [[1], [1, 3], [3], [2], [2, 3], [1, 4], [4]],
  );
  const invalid = [...challengers([lots.slice(0, 2), [lots[1]]])];
  assert.ok(!invalid.some((row) => row.length === 2 && row.every((v) => v === lots[1])));
});
