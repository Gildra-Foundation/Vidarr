import test from "node:test";
import assert from "node:assert/strict";
import { auctionGearCostBreakdown } from "../../../lib/wow/auctionGearCost.ts";
import { gearNumbers } from "../../../lib/wow/auctionGearCore.ts";

test("Unverified improvement requests aggregate identical SKUs before quoting without certifying a purchase",()=>{
  const cost=(rows,price={})=>auctionGearCostBreakdown([],rows.map(([itemId,quantity,kind="gem"])=>({itemId,quantity,kind})),price,1000);
  const out=cost([[2,1],[1,1],[2,2,"enchant"]],{2:{ladder:[[2,1],[4,2]]}});
  assert.deepEqual(out.enhancements.map(x=>[x.itemId,x.quantity,x.quotedCopper]),[[2,3,10],[1,1,null]]);
  assert.equal(out.budgetCertified,false);
  assert.throws(()=>cost([[1,Number.MAX_SAFE_INTEGER],[1,1]]),/invalid_commodity_quantity/);
  for(const row of [[0,2],[1,0],[1,2,"trinket"],[1,NaN]])assert.throws(()=>cost([row]),/invalid_enhancement_request/);
});

test("Repriced leaders never publish a missing, unsafe or over-budget receipt",()=>{
  const sum=(base,budget,...amounts)=>gearNumbers(82,Float64Array.from(amounts),[base,budget],1)[0];
  const max=Number.MAX_SAFE_INTEGER;
  assert.equal(sum(11,21,5,3,2),21);
  assert.equal(sum(11,20,5,3,2),-1);
  assert.equal(sum(0,0),0);
  assert.equal(sum(max-3,max,2,1),max);
  for(const amount of [4,NaN,-1,1.5])assert.equal(sum(max-3,max,amount),-1);
});
