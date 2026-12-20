import { test } from "node:test";
import assert from "node:assert/strict";
import { gearNumbers } from "../../../lib/wow/auctionGearCore.ts";

test("Substitution needs strict savings at worst marginal demand across distinct original positions", () => {
  for (const second of [2,3,4,0]) for (const flags of [0,1,2,4]) {
    const data=new Float64Array([
      0,10,2,10,0,9, 0,11,2,11,0,9, 0,10,2,10,0,9,
      1,10,2,10,flags,9, 1,12,2,13,0,9,
    ]);
    const result=gearNumbers(55,data,[10,second?2:1,2,1,...(second?[second,1]:[]),11,1,3,1,12,1,4,1],15);
    assert.equal(result[0],flags===1 ? 2 : second||Infinity);
    assert.equal(result[4],Number(flags!==2 && (flags===1 || second===2))+1);
    assert.equal(result[13],0);
    assert.equal(result[2],Number(flags===2));
  }
});

test("Every installed enchant needs its own cheaper certified substitute", () => {
  // All three share a base effect. The cheap candidates cover disjoint enchants.
  const input=new Float64Array([9,5,5, 1,2,3, 9,1,2, 1,4,3, 9,3,4, 5,2,6]);
  const check=()=>Array.from(gearNumbers(56,input,[3],12).slice(0,4));
  assert.deepEqual(check(),[1,1,1,1]);
  input[16]=NaN;
  assert.deepEqual(check(),[0,1,0,1]);
  input[8]=5;
  assert.deepEqual(check(),[0,0,0,0]);
});
