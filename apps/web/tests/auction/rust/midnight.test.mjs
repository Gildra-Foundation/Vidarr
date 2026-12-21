import { test } from "node:test";
import assert from "node:assert/strict";
import { gearNumbers } from "../../../lib/wow/auctionGearCore.ts";

const row=(position,id,rating,price,second=2*price)=>[position,id,14276,0,0,rating,0,price,second,3*price,0];
const cells=(second=28)=>{
  const choices=[row(4,240864,13,10),row(7,240895,15,14,second),row(9,240896,17,40)];
  return gearNumbers(62,new Float64Array([...choices.flat(),...choices.flat(),...choices.flat()]),[3,3,3,0],75);
};
test("Third distinct physical gem receipt uses exact stock and accepts only strict improvements",()=>{
  for (const second of [28,50,Infinity]) {
    const data=cells(second);
    const index=gearNumbers(66,data,[],102);
    const [target,cost,axis]=gearNumbers(63,data,[0,0,2,1,2,0,0,0,0],15);
    assert.deepEqual([cost,axis],[60,2]);
    const [cut,threshold]=gearNumbers(64,index,[target,cost,axis,-1,0,NaN],2);
    assert.equal(cut,second===28 ? 2 : -1);
    assert.equal(threshold,second===28 ? 38 : 60);
    assert.equal(gearNumbers(64,index,[target,cost,axis,0,1,threshold],2)[0],second===28 ? 2 : 0);
  }
});
test("Equal price witnesses preserve physical positions and never count identical orders twice",()=>{
  const data=cells();
  const run=(a,b,c,n)=>Array.from(gearNumbers(65,data,[a,b,c,n,0,0,0,0,0],15));
  assert.deepEqual(run(0,0,1,2),[4,7,4,7,4,4]);
  assert.deepEqual(run(0,0,1,3),[]);
  assert.deepEqual(run(0,1,2,3),[4,9,7,7,4,9,7,9,4,9,4,7,9,7,4]);
});
