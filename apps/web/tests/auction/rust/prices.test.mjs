import {test} from "node:test";
import assert from "node:assert/strict";
import { auctionPlanCost } from "../../../lib/wow/auctionGearPlanner.ts";
import { exactCommodityQuote, createExactCommodityPriceCache } from "../../../lib/wow/auctionGearCost.ts";

test("Ladders include the partially filled level and reject an invalid unused tail", () => {
  for (let count=1;count<70;count++) {
    const ladder = Array.from({length:9},(_,i)=>[1+i*i, i+1]);
    const units=ladder.flatMap(([p,q])=>Array(q).fill(p)).slice(0,count);
    const quote=exactCommodityQuote(ladder,count);
    assert.deepEqual(quote.levels.flatMap(l=>Array(l.quantity).fill(l.unitCopper)), units);
    assert.equal(quote.totalCopper,units.length===count?units.reduce((a,b)=>a+b,0):null);
    assert.equal(quote.missingQuantity,count-units.length);
  }
  for(const invalid of [NaN,2,2.1,Infinity,"3",-1]) {
    assert.throws(()=>exactCommodityQuote([[2,1],[invalid,1]],1),/invalid_commodity_ladder/);
  }
  assert.throws(()=>exactCommodityQuote([[Number.MAX_SAFE_INTEGER,2]],2),/invalid_budget/);
  assert.throws(()=>exactCommodityQuote([],0),/invalid_commodity_quantity/);
  const ladder=[[2,1],[5,4]];
  const cache=createExactCommodityPriceCache({1:{ladder}});
  assert.equal(cache.cost(1,2),7);
  ladder[0][0]=42;
  cache.quote(1,2).levels[0].quantity=234;
  assert.deepEqual(cache.quote(1,1),exactCommodityQuote([[2,1]],1));
  assert.deepEqual(cache.quote(1,2),exactCommodityQuote([[2,1],[5,4]],2));
  assert.deepEqual(cache.quote(2,1),exactCommodityQuote([],1));
});

test("A physical auction is billed once, with exact identity, stock and safe copper", () => {
  const ring=(slot,extra={})=>({candidate:{slotType:slot,itemId:2},quantity:2,auctionId:4,costCopper:10,variantKey:"v",...extra});
  const first=ring("a");
  assert.equal(auctionPlanCost([first,ring("b")]),10);
  assert.equal(auctionPlanCost([first,ring("b",{auctionId:5})]),20);
  for(const override of [{quantity:1},{variantKey:"v2"},{costCopper:12},{auctionId:"4"},{candidate:{slotType:"b",itemId:3}}]){
    assert.throws(()=>auctionPlanCost([first,ring("b",override)]),/invalid_auction_selection/);
  }
  assert.throws(()=>auctionPlanCost([first,first]),/invalid_auction_selection/);
  assert.throws(()=>auctionPlanCost([first,ring("b"),ring("c")]),/auction_quantity_exceeded/);
  assert.throws(()=>auctionPlanCost([first,ring("b",{auctionId:8,costCopper:Number.MAX_SAFE_INTEGER})]),/invalid_budget/);
});

test("Prepared enhancement tiers preserve stock, snapshot and deferred overflow",()=>{
  const ladder=[[1,1],[9,2]];
  const cache=createExactCommodityPriceCache({1:{ladder},2:{ladder:[[Number.MAX_SAFE_INTEGER,4]]}});
  assert.equal(cache.cost(1,1),1);
  ladder[0][0]=5;
  assert.deepEqual([...cache.tiers(1,4)],[1,10,19,-1]);
  assert.deepEqual([...cache.tiers(2,3)],[Number.MAX_SAFE_INTEGER,-4,-4]);
  assert.deepEqual([...cache.tiers(3,2)],[-1,-1]);
  assert.throws(()=>cache.tiers(1,181),/invalid_commodity_quantity/);
});
