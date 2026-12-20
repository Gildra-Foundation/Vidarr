import { test } from "node:test";
import assert from "node:assert/strict";
import { auctionVariantKey } from "../../../lib/wow/auctionItemVariant.ts";
import { supportedAuctionModifiers } from "../../../lib/wow/gearItemModifiers.ts";
import { gearNumbers } from "../../../lib/wow/auctionGearCore.ts";
import { createAuctionGearDiscovery,refreshAuctionGearDiscovery } from "../../../lib/wow/auctionGearDiscovery.ts";

test("Affordable variants preserve physical order through sorted and unsorted bonuses, duplicate modifiers and a refresh",()=>{
  const offers=Array.from({length:600},(_,i)=>({auctionId:i+1,itemId:3+i%7,quantity:1,buyoutCopper:10+i%3,
    contextId:i%5,bonusIds:i%2?[2,1]:[1,2],modifiers:i%17===0?[{type:9,value:2},{type:9,value:2}]:
      i%11===0?[{type:71,value:1}]:i%2?[{type:28,value:1},{type:9,value:88}]:[{type:9,value:88},{type:28,value:1}]}));
  const result=createAuctionGearDiscovery({offers,id:"a"},11);
  for(const [id,rows] of [["a",offers],["b",offers.slice().reverse()]]) {
    refreshAuctionGearDiscovery(result,{id,offers:rows});
    const valid=rows.filter(o=>o.buyoutCopper<=11),groups=new Map(),unsupported=new Map();
    for(const row of valid) {
      if(!supportedAuctionModifiers(row.modifiers)) {
        unsupported.set(row.itemId,(unsupported.get(row.itemId)??0)+1);
        continue;
      }
      const key=auctionVariantKey(row);
      if(!groups.has(key))groups.set(key,[]);
      groups.get(key).push(row);
    }
    assert.equal(result.affordableLots,valid.length);
    assert.deepEqual(result.itemIds,[3,4,5,6,7,8,9]);
    assert.deepEqual([...result.offers],[...groups]);
    assert.deepEqual([...result.unsupportedLotsByItem],[...unsupported]);
  }
});
test("Rust assigns one descriptor per exact variant and counts unsupported offers in catalog coverage",()=>{
  const data=new Float64Array([
    100,7,0,0,0, 100,7,0,0,0, 101,7,0,0,0, 99,5,0,0,1,71,22, 1,7,2,0,0,
  ]);
  assert.deepEqual(Array.from(gearNumbers(70,data,[100,5],11)),[4,1,1,0,-1,2,5,7]);
});

test("Variant keys remain byte-identical to persisted keys without mutating provider arrays",async()=>{
  const {createHash}=await import("node:crypto");
  for (const bonusIds of [[],[8],[3,2]]) for (const modifiers of [[],[{type:9,value:88}],[{type:28,value:7},{type:9,value:88}]]) {
    const offer={itemId:2671,contextId:31,bonusIds,modifiers}, before=structuredClone(offer);
    const value=JSON.stringify([2671,31,[...bonusIds].sort((a,b)=>a-b),[...modifiers].sort((a,b)=>a.type-b.type)]);
    assert.equal(auctionVariantKey(offer),"auction:"+createHash("sha256").update(value).digest("hex").slice(0,32));
    assert.deepEqual(offer,before);
  }
});

test("Catalog priority is stable within level brackets and does not exclude unknown scaling",()=>{
  const hints=Array.from({length:1001},(_,i)=>[i%8?i%94:0,(i*7)%12]);
  for (const level of [1,40,81,90]) {
    const fit=i=>hints[i][0]&&hints[i][0]<=level ? level-hints[i][0] : Infinity;
    const over=i=>Number(hints[i][0]>level);
    const order=hints.map((_,i)=>i).sort((a,b)=>fit(a)-fit(b)||over(a)-over(b)||hints[b][1]-hints[a][1]);
    assert.deepEqual(Array.from(gearNumbers(71,new Float64Array(hints.flat()),[level],hints.length)),order);
  }
});
