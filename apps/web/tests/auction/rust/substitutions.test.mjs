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

test("Two scrolls price a shared SKU together, skip restricted witnesses and keep tied pairs", () => {
  for (const extra of [[],[2,5,50,8,1,2,1],[2,5,0,3,NaN,NaN,1]]) {
    for (const both of [2,6,9,NaN]) {
      const data = new Float64Array([
        0,5,50,0,1,both,1, 0,6,60,0,3,6,0,
        1,5,50,0,1,both,1, 1,7,70,0,3,6,2,
        ...extra,
      ]);
      const proof=gearNumbers(57,data,[0,1],4);
      assert.deepEqual(Array.from(proof),[Number(!extra.length && both>6),0,0,Number(!extra.length && both<6)]);
    }
  }
});

test("An armor exchange needs both sides and an exclusive consumable per slot", () => {
  const data = [1,0,0,0,0,0,0, 1,5,50,0,1,2,NaN, 0,6,60,0,4,8,NaN, 0,7,70,0,1,2,NaN];
  const run = (rows,...rules)=>Array.from(gearNumbers(57,new Float64Array(rows),[1,0,...rules],4));
  assert.deepEqual(run(data,0,6,5,7),[1,0,0,0]);
  assert.deepEqual(run(data,0,6,5,8),[0,0,0,0]);
  assert.deepEqual(run([...data,2,4,50,8,1,2,NaN],0,6,5,7),[0,0,0,0]);
});

test("Jewelry uses four independent coordinates, first versus last unit and a paid-only minimum", () => {
  // 3 haste without a scroll and 1+2 haste have equal totals. Crit cannot replace haste.
  const input=new Float64Array([
    0,3,0,0,7,9,1, 0,1,0,0,1,2,1, 3,0,0,0,5,6,1,
    0,0,0,0,0,0,0, 0,2,0,0,1,4,1,
  ]);
  const run=()=>gearNumbers(58,input,[3],30);
  const a=run();
  assert.equal(a[0],a[15]);
  assert.deepEqual(Array.from(a.slice(1,5)),[7,1,6,6]);
  assert.equal(a[22],0);
  input[33]=5;
  assert.equal(run()[2],0);
  input[33]=Infinity;
  assert.deepEqual(Array.from(run().slice(1,5)),[7,0,9,Infinity]);
});

test("Two-ring and neck proof is strict, overflow-safe and matches an exhaustive reference", () => {
  const left=[0,5,128,3,1,4],right=[0,3,128,7,1,6],neck=[1,3,128,4];
  const table=gearNumbers(59,new Float64Array([...left,...right,...neck]),[3,3],23);
  let queries=0;
  for (const a of [0,1,128]) for (const b of [0,1,128]) for (const c of [0,1,128]) {
    for (let cost=0;cost<20;cost++) {
      let cheaper=false;
      for(let i=0;i<left.length;i+=2) for(let j=0;j<right.length;j+=2) {
        const rating=left[i]+right[j],price=left[i+1]+right[j+1];
        if (rating===a+b && price<cost) cheaper=true;
        if (c) for(let k=0;k<neck.length;k+=2) if (rating+neck[k]===a+b+c && price+neck[k+1]<cost+5) cheaper=true;
      }
      assert.equal(!!gearNumbers(60,table,[1,a,cost,b,0,c||NaN,5],1)[0],cheaper);
      queries++;
    }
  }
  assert.equal(queries,540);
  assert.equal(gearNumbers(60,table,[1,0,Number.MAX_SAFE_INTEGER,1,1,128,1],1)[0],0);
  assert.equal(gearNumbers(60,table,[0,0,9,0,0,NaN,NaN],1)[0],0);
});

test("Two spell-power scrolls use an exact progressive ladder before contributing copper savings",()=>{
  const table = new Float64Array([
    0,0,0,0,0,0,0, 0,3830,50,0,2,7,7,
    1,2505,60,0,9,18,14, 1,3830,50,0,2,7,7,
  ]);
  assert.deepEqual(Array.from(gearNumbers(61,table,[0,1],4)),[2,0,0,0]);
  table[12]=NaN;
  assert.deepEqual(Array.from(gearNumbers(61,table,[0,1],4)),[0,0,0,0]);
});

test("An optional second unit above safe copper range cannot defeat an affordable scroll", async()=>{
  const {enchantPairTable} = await import("../../../lib/wow/auctionGearCore.ts");
  const option={socket:null,retained:false,enhancement:{simulationId:5,consumableItemId:55}};
  const table=enchantPairTable([[option],[option]],(_,n)=>{
    if (n===2) throw new Error("invalid_budget");
    return Number.MAX_SAFE_INTEGER;
  },()=>2);
  assert.deepEqual(Array.from(gearNumbers(61,table,[0,1],1)),[0]);
});
