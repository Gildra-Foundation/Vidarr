import test from "node:test";
import assert from "node:assert/strict";
import { pveTrinketRestriction } from "../../../scripts/replay-auction-necklaces.mjs";
import { effectStatus } from "../../../scripts/replay-auction-trinkets.mjs";

const host = { itemId: 245751, itemLevel: 243, setId: 1458, enhancements: { socketCount: 0 } };
const proof = {
  itemId: host.itemId,
  level: host.itemLevel,
  expected: [["use", 336126]],
  found: [],
  empty: false,
  baseDriversOnly: true,
};

test("only verified Gladiator hosts bypass the set restriction in the PvE replay", () => {
  for (const itemId of [219931, 219932, 219933, 245751, 245752, 245753]) {
    assert.equal(pveTrinketRestriction({ ...host, itemId }, 1458), undefined);
  }
  assert.equal(pveTrinketRestriction({ ...host, itemId: 270173 }, 1458), "set_unverified");
  assert.equal(pveTrinketRestriction(host, 2070), "set_unverified");
  assert.equal(pveTrinketRestriction({ ...host, setId: 0 }, 1458), "set_unverified");
  assert.equal(pveTrinketRestriction({ ...host, enhancements: { socketCount: 1 } }, 1458), "socket_unverified");
});
test("a control break can be inactive only for the two verified medallions without additional effects", () => {
  for (const itemId of [219931, 245751]) {
    assert.equal(effectStatus({ ...proof, itemId }, { ...host, itemId }), "admitted");
  }
  for (const change of [
    { baseDriversOnly: false },
    { baseDriversOnly: undefined },
    { expected: [["use", 345231]] },
    { expected: [...proof.expected, ["equip", 345229]] },
    { found: [["equip", 345229]] },
    { empty: true },
    { level: 240 },
  ]) {
    assert.notEqual(effectStatus({ ...proof, ...change }, host), "admitted");
  }
  assert.notEqual(effectStatus(proof, { ...host, setId: 0 }), "admitted");
  assert.notEqual(effectStatus({ ...proof, itemId: 245752 }, { ...host, itemId: 245752 }), "admitted");
});

test("Tarot requires both paired slot controls and the exact inactive driver", () => {
  const tarot = { itemId: 128978, itemLevel: 17, setId: 0 };
  const score = { n: 100, seed: 34001, dps: 250000, se: 1000 };
  const row = {
    ...proof,
    itemId: tarot.itemId,
    level: tarot.itemLevel,
    expected: [["other", 226221]],
    tarotControl: [score, score],
  };
  assert.equal(effectStatus(row, tarot), "admitted");
  for (const change of [
    { tarotControl: undefined },
    { tarotControl: [score] },
    { tarotControl: [score, { ...score, n: 1 }] },
    { tarotControl: [score, { ...score, seed: 34002 }] },
    { tarotControl: [{ ...score, dps: NaN }, score] },
    { expected: [["use", 226221]] },
    { expected: [...row.expected, ["equip", 345229]] },
    { found: [["use", 226221]] },
    { empty: true },
    { baseDriversOnly: false },
    { level: 23 },
  ])
    assert.notEqual(effectStatus({ ...row, ...change }, tarot), "admitted");
  assert.notEqual(effectStatus(row, { ...tarot, setId: 1458 }), "admitted");
  assert.notEqual(effectStatus({ ...row, itemId: 123891 }, { ...tarot, itemId: 123891 }), "admitted");
});
