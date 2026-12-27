import test from "node:test";
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { baskets } from "../../../scripts/verify-auction-fury90-baskets.mjs";

const gear = {
  neck: { name: "chain", encoded_item: "chain,id=273781,bonus_id=6652" },
  finger1: { name: "ring", encoded_item: "ring,id=272150,bonus_id=12850" },
};
const plan = {
  snapshot: "eu", realm: 1, parts: [], cost: 0, total: 25,
  commands: ["finger1=,id=272150,bonus_id=12850,gem_id=240874", "neck=,id=273781,bonus_id=6652,gem_id=240874"],
  enhancements: [["NECK","gem",240874,240874], ["FINGER_1","gem",240874,240874]],
};
function source(snapshot, ladder) {
  assert.ok(["eu","us"].includes(snapshot));
  return {
    realms: new Set([1, 2]),
    prices: { 240874: { ladder: ladder ?? [[10, 1],[snapshot === "eu" ? 15 : 30, 1]] } },
    goods: { entries: [{ kind:"gem", id:240874, item:240874, slots:["neck","finger1"] }] },
  };
}

test("preserves input byte hashes and order across realms with identical commands", () => {
  const calls = [];
  const lines = [
    " " + JSON.stringify(plan) + "\r",
    JSON.stringify({ ...plan, snapshot:"us", total:40 }),
    JSON.stringify({ ...plan, realm:2 }) + "  ",
  ];
  const actual = baskets(Buffer.from(lines.join("\n")), gear, (snapshot) => {
    calls.push(snapshot);
    return source(snapshot);
  });
  assert.deepEqual(actual, lines.map((line, index) => ({
    receipt: hash("sha256", line), index, total: JSON.parse(line).total,
  })));
  assert.deepEqual(calls, ["eu","us"]);
});

test("rejects replaced gear, malformed baskets, changed commands and unknown market scopes", () => {
  const check = changes => baskets(Buffer.from(JSON.stringify({ ...plan, ...changes }) + "\n"), gear, source);
  assert.equal(check({}).length, 1);
  for (const changes of [
    { cost:1 }, { parts:[["NECK","other",1,12]] }, { enhancements:[] },
    { enhancements:[["HEAD","gem",240874,240874]] },
    { enhancements:[["NECK","gem",240874,240874,1]] },
    { commands:plan.commands.slice(1) }, { realm:3 }, { snapshot:"us" },
    { total:20 }, { total:12500001 },
  ]) assert.throws(() => check(changes));
});

test("two identical gems require stock on two distinct eligible hosts", () => {
  const bytes = Buffer.from(JSON.stringify(plan));
  assert.throws(() => baskets(bytes, gear, name => source(name, [[10, 1]])));
  for (const rule of [{ slots:["neck"] }, { category:698 }, { item:240875 }]) {
    const market = source("eu");
    Object.assign(market.goods.entries[0], rule);
    assert.throws(() => baskets(bytes, gear, () => market));
  }
});

test("the session supplement extends existing purchases without overlapping combat keys", async () => {
  const { basketRows } = await import("../../../scripts/verify-auction-fury90-gems.mjs");
  const encoded = rows => Buffer.from(rows.map(row => JSON.stringify(row) + "\n").join(""));
  const check = (rows, existing = [], overrides = {}) => {
    const bytes = encoded(rows);
    return basketRows(bytes, { sha256:hash("sha256", bytes), count:rows.length, ...overrides }, existing);
  };
  assert.deepEqual(check([plan], [{ ...plan, realm:2 }]), [plan]);
  assert.throws(() => check([plan], [plan]), /duplicate retained/);
  assert.throws(() => check([plan,plan]), /duplicate retained/);
  assert.throws(() => check([{ ...plan, parts:[["NECK","new",7,11]] }]), /equipment purchase/);
  assert.throws(() => check([plan], [], { count:2 }));
  assert.throws(() => check([plan], [], { sha256:"bad" }));
});
